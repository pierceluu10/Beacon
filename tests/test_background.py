"""The background queue on its own: fake agents that take a scripted course, a fake voice, and the floor held or free.
The voice-level workflows (a question answered or put off by speech) are in test_voice.py."""
import asyncio
from collections.abc import Awaitable, Callable

import pytest

import background
import main
from agent import BrowserStartError
from background import Background, CommandFirst
from voice import Heard

TIMEOUT_SECONDS = 5  # every scenario settles in well under a second; a hang fails instead
TICK = 0.01
Script = Callable[[str, Callable, Callable], Awaitable[str]]


class FakeAgent:
    """Runs `script(task, confirm, ask)` as its task; records being opened and closed."""

    def __init__(self, log: list[str], script: Script, confirm, ask, fail_to_open: Exception | None = None) -> None:
        self._log, self._script, self._confirm, self._ask, self._fail = log, script, confirm, ask, fail_to_open

    async def __aenter__(self) -> "FakeAgent":
        if self._fail:
            raise self._fail
        self._log.append("opened")
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        self._log.append("closed")

    async def run(self, task: str) -> str:
        return await self._script(task, self._confirm, self._ask)


async def answer(task: str, confirm, ask) -> str:
    return f"done {task}"


def held_until(gate: asyncio.Event) -> Script:
    async def script(task: str, confirm, ask) -> str:
        await gate.wait()
        return f"done {task}"
    return script


class Harness:
    """A Background with a fake voice: `said` is every line spoken; confirm and ask answer from `answers`, where an
    exception is raised instead of answered."""

    def __init__(self, script: Script = answer, answers: list | None = None, fail_to_open: Exception | None = None,
                 errors: tuple[type[Exception], ...] = (BrowserStartError, RuntimeError)) -> None:
        self.said: list[str] = []
        self.asked: list[str] = []
        self.log: list[str] = []
        self.answers = list(answers or [])
        self.floor = asyncio.Lock()
        self.background = Background(
            lambda confirm, ask: FakeAgent(self.log, script, confirm, ask, fail_to_open), self.floor, self._say,
            self._reply, self._reply, lambda error: f"spoken {type(error).__name__}", errors)

    async def _say(self, line: str) -> None:
        self.said.append(line)

    async def _reply(self, question: str):
        self.asked.append(question)
        reply = self.answers.pop(0)
        if isinstance(reply, BaseException) or isinstance(reply, type) and issubclass(reply, BaseException):
            raise reply
        return reply


async def until(condition: Callable[[], bool]) -> None:
    while not condition():
        await asyncio.sleep(TICK)


def scenario(body: Callable[[Harness], Awaitable[None]], harness: Harness) -> Harness:
    async def run() -> None:
        worker = asyncio.create_task(harness.background.run())
        try:
            await asyncio.wait_for(body(harness), TIMEOUT_SECONDS)
        finally:
            worker.cancel()
            await asyncio.wait({worker})
        if harness.floor.locked():  # nothing may still be waiting to speak once Beacon has shut down
            harness.floor.release()
        await asyncio.sleep(TICK * 5)
    asyncio.run(run())
    print("said:", harness.said, "asked:", harness.asked, "log:", harness.log)
    return harness


def test_tasks_run_one_at_a_time_in_order_and_each_result_is_reported():
    gate = asyncio.Event()

    async def body(h: Harness) -> None:
        assert await h.background.use({"action": "start", "title": "Flights", "task": "find flights"}) == \
            background.STARTED.format(title="Flights")
        await until(lambda: h.log == ["opened"])
        assert await h.background.use({"action": "start", "title": "Weather", "task": "check weather"}) == \
            background.QUEUED.format(title="Weather", ahead="Flights")
        assert h.background.status() == "Running: Flights. Queued: Weather."
        gate.set()
        await until(lambda: len(h.said) == 2)

    h = scenario(body, Harness(held_until(gate)))
    assert h.said == ["Flights: done find flights", "Weather: done check weather"]
    assert h.log == ["opened", "closed", "opened", "closed"], "each task gets a browser of its own, closed after"
    assert h.background.status() == "Finished: Flights: done find flights Weather: done check weather"


def test_a_report_waits_while_the_user_is_in_a_conversation():
    async def body(h: Harness) -> None:
        async with h.floor:
            h.background.start("Flights", "find flights")
            await until(lambda: "closed" in h.log)
            await asyncio.sleep(TICK * 5)
            assert h.said == [], "a report spoke over the conversation in front"
        await until(lambda: h.said)

    assert scenario(body, Harness()).said == ["Flights: done find flights"]


def test_a_question_waits_for_the_floor_and_gets_the_answer():
    async def script(task: str, confirm, ask) -> str:
        return "booked" if await confirm("Book the 6 pm one?") else "not booked"

    async def body(h: Harness) -> None:
        async with h.floor:
            h.background.start("Flights", "book a flight")
            await asyncio.sleep(TICK * 5)
            assert h.asked == [], "a question interrupted the conversation in front"
        await until(lambda: h.said)

    h = scenario(body, Harness(script, answers=[True]))
    assert h.asked == ["About Flights: Book the 6 pm one?"] and h.said == ["Flights: booked"]


def test_a_new_command_instead_of_an_answer_goes_first_and_the_question_comes_back():
    async def script(task: str, confirm, ask) -> str:
        return f"picked {await ask('Which seat?')}"

    async def body(h: Harness) -> None:
        h.background.start("Flights", "pick a seat")
        await until(lambda: h.asked)
        # The conversation the passed-on command starts takes the floor within the yield.
        await asyncio.sleep(background.YIELD_SECONDS / 2)
        async with h.floor:
            await asyncio.sleep(background.YIELD_SECONDS)
            assert len(h.asked) == 1, "the question came back while the user's command was being carried out"
        await until(lambda: h.said)

    h = scenario(body, Harness(script, answers=[CommandFirst, "the aisle"]))
    assert h.asked == ["About Flights: Which seat?"] * 2 and h.said == ["Flights: picked the aisle"]


def test_stop_as_the_answer_stops_that_task_only_and_says_so():
    async def script(task: str, confirm, ask) -> str:
        if task == "book":
            await confirm("Book it?")
        return f"done {task}"

    async def body(h: Harness) -> None:
        h.background.start("Booking", "book")
        h.background.start("Weather", "weather")
        await until(lambda: len(h.said) == 2)

    h = scenario(body, Harness(script, answers=[asyncio.CancelledError]))
    assert h.said == ["Booking: Stopped.", "Weather: done weather"]
    assert h.log == ["opened", "closed", "opened", "closed"]


def test_cancel_stops_the_running_task_and_drops_the_queue_without_a_report():
    gate = asyncio.Event()

    async def body(h: Harness) -> None:
        assert h.background.cancel() == background.NOTHING_RUNNING
        h.background.start("Flights", "find flights")
        h.background.start("Weather", "check weather")
        await until(lambda: h.log == ["opened"])
        assert await h.background.use({"action": "cancel"}) == "Cancelled Flights, Weather."
        await until(lambda: h.log == ["opened", "closed"])
        await asyncio.sleep(TICK * 5)
        assert h.background.status() == background.NOTHING_RUNNING
        h.background.start("Later", "later")  # the worker carries on after a cancel
        gate.set()
        await until(lambda: h.said)

    h = scenario(body, Harness(held_until(gate)))
    assert h.said == ["Later: done later"], "a cancelled task was reported"


def test_a_failed_task_is_reported_and_the_next_one_still_runs():
    async def script(task: str, confirm, ask) -> str:
        if task == "breaks":
            raise RuntimeError("page gone")
        return f"done {task}"

    async def body(h: Harness) -> None:
        h.background.start("Broken", "breaks")
        h.background.start("Fine", "works")
        await until(lambda: len(h.said) == 2)

    assert scenario(body, Harness(script)).said == ["Broken: spoken RuntimeError", "Fine: done works"]


def test_a_browser_that_will_not_open_is_reported():
    async def body(h: Harness) -> None:
        h.background.start("Flights", "find flights")
        await until(lambda: h.said)

    h = scenario(body, Harness(fail_to_open=BrowserStartError("no Chrome")))
    assert h.said == ["Flights: spoken BrowserStartError"]


def test_shutting_down_closes_the_running_browser_and_drops_unsaid_reports():
    gate = asyncio.Event()

    async def body(h: Harness) -> None:
        await h.floor.acquire()  # the user is talking, so the first report waits
        h.background.start("First", "first")
        h.background.start("Second", "second")
        gate.set()
        await until(lambda: h.log.count("opened") == 2 and h.log.count("closed") == 1)
        gate.clear()

    async def stall(task: str, confirm, ask) -> str:
        if task == "second":
            await asyncio.Event().wait()
        return f"done {task}"

    h = scenario(body, Harness(stall))
    assert h.log == ["opened", "closed", "opened", "closed"] and h.said == []


@pytest.mark.parametrize("arguments, result", [
    ({"action": "start", "title": "X"}, background.NO_TASK),
    ({"action": "start", "task": "  "}, background.NO_TASK),
    ({"action": "start", "task": "find flights"}, background.STARTED.format(title=background.UNTITLED)),
    ({"action": "pause"}, background.UNKNOWN_ACTION.format(action="pause")),
    ({}, background.UNKNOWN_ACTION.format(action=None)),
    ({"action": "status"}, background.NOTHING_RUNNING),
], ids=["no task", "blank task", "no title", "unknown action", "no action", "idle status"])
def test_the_tool_answers_malformed_calls_instead_of_failing(arguments, result):
    async def body(h: Harness) -> None:
        assert await h.background.use(arguments) == result

    scenario(body, Harness(held_until(asyncio.Event())))


@pytest.mark.parametrize("answer, yes_no, command", [
    (Heard("Hey Jarvis, open Spotify."), False, True),
    (Heard("Hey Jarvis."), True, True),
    (Heard("Hey Jarvis, yes."), True, False),
    (Heard("Jarvis, no."), True, False),
    (Heard("open Spotify", pushed=True), True, True),
    (Heard("open Spotify", pushed=True), False, False),
    (Heard("yes", pushed=True), True, False),
    (Heard("the aisle seat"), False, False),
    (Heard("what time is it"), True, False),
], ids=["named command", "the name alone", "named yes", "named no", "held key, yes-or-no question",
        "held key, open question", "held-key yes", "plain answer", "talk in the room"])
def test_a_new_command_is_told_from_an_answer(answer, yes_no, command):
    assert main.new_command(answer, ("Jarvis",), yes_no) is command


class AnsweringEars:
    """Says nothing and hears the given answers in turn; records what is passed on."""

    def __init__(self, *answers: Heard) -> None:
        self._answers, self.passed = list(answers), []

    async def say(self, line: str) -> None:
        pass

    async def hear(self, timeout: float | None = None) -> Heard | None:
        return self._answers.pop(0) if self._answers else None

    def pass_on(self, heard: Heard) -> None:
        self.passed.append(heard)


@pytest.mark.parametrize("yielding", [True, False], ids=["background", "in front"])
def test_only_a_background_question_passes_a_new_command_on(yielding):
    ears = AnsweringEars(Heard("Hey Jarvis, open Spotify."), Heard("yes"))

    async def asked() -> bool:
        return await main.confirm(ears, "Book it?", ("Jarvis",), yielding)

    if yielding:
        with pytest.raises(CommandFirst):
            asyncio.run(asked())
        assert ears.passed == ["Hey Jarvis, open Spotify."]
    else:
        assert asyncio.run(asked()) is True and ears.passed == [], "the task in front lost its answer"


def test_a_yes_said_with_the_name_is_a_yes():
    assert asyncio.run(main.confirm(AnsweringEars(Heard("Hey Jarvis, yes.")), "Book it?", ("Jarvis",))) is True
