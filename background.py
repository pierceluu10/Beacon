"""Work handed off to the background. Each task gets a browser of its own, never the user's screen, and they run one at
a time while the user goes on talking to Beacon. A result is spoken once the user is free, and so is a question."""
import asyncio
import sys
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from agent import Agent, Ask, Confirm

# Read by the background agent after its prompt: nobody watches it, and its last message becomes a report.
BACKGROUND_NOTE = ("You are working in the background: the user is not watching and is busy with something else. Do the "
                   "whole task without narrating. Google Search blocks this browser with a CAPTCHA, so search with "
                   "https://duckduckgo.com/html/?q=... or go straight to the site. Ask the user only when you cannot go "
                   "on, since a question interrupts them. Your final message is spoken later as a report, so state the "
                   "result itself, complete on its own, in under 35 words. This browser closes when you finish, so "
                   "never offer to carry on from where you left it.")
UNTITLED = "Background task"
REPORT = "{title}: {answer}"
ASKED = "About {title}: {question}"
STARTED = "Started {title!r} in the background."
QUEUED = "Queued {title!r} in the background, after {ahead}."
NO_TASK = "Nothing started: give the task to run."
UNKNOWN_ACTION = "Unknown action {action!r}: use start, status or cancel."
NOTHING_RUNNING = "Nothing is running in the background."
CANCELLED = "Cancelled {titles}."
STOPPED = "Stopped."
STATUS_RUNNING = "Running: {title}."
STATUS_QUEUED = "Queued: {titles}."
STATUS_DONE = "Finished: {results}"
KEPT_RESULTS = 5
YIELD_SECONDS = 0.5  # lets the conversation the user just started take the floor before the question is asked again


class CommandFirst(Exception):  # noqa: N818 (a signal, not a failure)
    """The user gave Beacon a new command instead of answering a background question. It goes first, and the question
    is asked again after it."""


@dataclass
class Job:
    title: str
    task: str


class Background:
    """The queue of handed-off tasks and the one worker that runs them. `floor` is held by whoever is in a conversation
    with the user; a report or a question waits for it, so nothing is said over the user or the task in front."""

    def __init__(self, make: Callable[[Confirm, Ask], Agent], floor: asyncio.Lock, say: Callable[[str], Awaitable[None]],
                 confirm: Confirm, ask: Ask, spoken_error: Callable[[Exception], str],
                 errors: tuple[type[Exception], ...]) -> None:
        self._make, self._floor, self._say = make, floor, say
        self._confirm, self._ask, self._spoken_error, self._errors = confirm, ask, spoken_error, errors
        self._queue: deque[Job] = deque()
        self._ready = asyncio.Event()
        self._running: Job | None = None
        self._work: asyncio.Task | None = None
        self._cancelled = False
        self._finished: deque[str] = deque(maxlen=KEPT_RESULTS)
        self._reports: set[asyncio.Task] = set()

    async def use(self, arguments: dict) -> str:
        """The background tool of the agent in front."""
        action = arguments.get("action")
        if action == "start":
            task = str(arguments.get("task") or "").strip()
            return self.start(str(arguments.get("title") or "").strip() or UNTITLED, task) if task else NO_TASK
        if action == "status":
            return self.status()
        return self.cancel() if action == "cancel" else UNKNOWN_ACTION.format(action=action)

    def _titles(self) -> list[str]:
        return [job.title for job in [*filter(None, [self._running]), *self._queue]]

    def start(self, title: str, task: str) -> str:
        ahead = self._titles()
        self._queue.append(Job(title, task))
        self._ready.set()
        return QUEUED.format(title=title, ahead=", ".join(ahead)) if ahead else STARTED.format(title=title)

    def status(self) -> str:
        lines = [STATUS_RUNNING.format(title=self._running.title)] if self._running else []
        if self._queue:
            lines.append(STATUS_QUEUED.format(titles=", ".join(job.title for job in self._queue)))
        if self._finished:
            lines.append(STATUS_DONE.format(results=" ".join(self._finished)))
        return " ".join(lines) or NOTHING_RUNNING

    def cancel(self) -> str:
        """Stop the running task and drop the queue, without a report: the user asked for it and heard the answer."""
        titles = self._titles()
        self._queue.clear()
        if self._work and not self._work.done():
            self._cancelled = True
            self._work.cancel()
        return CANCELLED.format(titles=", ".join(titles)) if titles else NOTHING_RUNNING

    async def confirm(self, question: str) -> bool:
        """The running task's yes-or-no question, asked once the user is free."""
        return await self._converse(self._confirm, question)

    async def ask(self, question: str) -> str | None:
        return await self._converse(self._ask, question)

    async def _converse(self, asking: Callable[[str], Awaitable], question: str):
        line = ASKED.format(title=self._running.title, question=question)
        while True:
            async with self._floor:
                try:
                    return await asking(line)
                except CommandFirst:
                    pass
            await asyncio.sleep(YIELD_SECONDS)

    async def run(self) -> None:
        """The worker, for as long as Beacon runs."""
        try:
            while True:
                while not self._queue:
                    self._ready.clear()
                    await self._ready.wait()
                job = self._queue.popleft()
                self._report(job.title, await self._carry_out(job))
        finally:
            for report in self._reports:
                report.cancel()

    async def _carry_out(self, job: Job) -> str | None:
        """The task's result to report, or None when the user cancelled it."""
        self._running, self._cancelled = job, False
        self._work = asyncio.create_task(self._attempt(job.task))
        try:
            return await self._work
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():  # Beacon is shutting down
                raise
            return None if self._cancelled else STOPPED  # otherwise "stop" was the answer to its question
        except self._errors as error:
            print(repr(error), file=sys.stderr)
            return self._spoken_error(error)
        finally:
            self._running, self._work = None, None

    async def _attempt(self, task: str) -> str:
        # A browser per task, opened and closed in this one task as the browser server's client requires. Background
        # work can spare the second it takes, and no page or history carries over from the task before.
        async with self._make(self.confirm, self.ask) as agent:
            return await agent.run(task)

    def _report(self, title: str, answer: str | None) -> None:
        if answer is None:
            return
        line = REPORT.format(title=title, answer=answer)
        self._finished.append(line)
        task = asyncio.create_task(self._speak(line))  # the next task starts while this one waits for the user
        self._reports.add(task)
        task.add_done_callback(self._reports.discard)

    async def _speak(self, line: str) -> None:
        async with self._floor:  # asyncio's lock is first come, first served, so reports keep their order
            await self._say(line)
