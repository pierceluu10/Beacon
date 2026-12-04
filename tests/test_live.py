"""Background work end to end: the real model, real headless Chrome on public sites, and a scripted voice in place of
the microphone (the voice path itself is covered in test_voice.py). Costs a few cents and a few minutes, so it runs only
with BEACON_LIVE=1 and your own ANTHROPIC_API_KEY:

    BEACON_LIVE=1 uv run pytest -s tests/test_live.py
"""
import asyncio
import contextlib
import os
import re
import time
from collections.abc import AsyncIterator, Callable
from functools import partial
from pathlib import Path

import pytest

import background
import main
from memory import Memory
from side import Side
from voice import Heard

pytestmark = pytest.mark.skipif(not (os.environ.get("BEACON_LIVE") and os.environ.get("ANTHROPIC_API_KEY")),
                                reason="live: set BEACON_LIVE=1 and ANTHROPIC_API_KEY")
NAMES = main.Config().names
REPORT_SECONDS = 120  # a few page loads and model turns, with room for a slow site
HANDED_OFF_SECONDS = 30  # the command in front only starts the work, so it answers in a turn or two
QUIET_SECONDS = 10
TICK = 0.2
INTERJECT_AFTER_SECONDS = 2
REFUSED = re.compile(r"\b(didn't|did not|wasn't|was not|not (?:been )?submit|cancel|declined|stopped)", re.IGNORECASE)


class Voice:
    """Stands in for voice.Ears: prints and records every line, and answers a line Beacon says with `replies(line)`,
    once. `interjection` is said once while the task in front runs, as if the user spoke up mid-task."""

    def __init__(self, replies: Callable[[str], str | None] = lambda line: None, interjection: str = "") -> None:
        self.floor = asyncio.Lock()
        self.follow_up, self.working = 0, False
        self.said: list[str] = []
        self.passed: list[str] = []
        self._replies, self._interjection, self._unanswered = replies, interjection, ""

    async def say(self, line: str) -> None:
        print(f"{time.strftime('%H:%M:%S')} beacon: {line}")
        self.said.append(line)
        self._unanswered = line

    def say_later(self, line: str) -> None:
        print(f"{time.strftime('%H:%M:%S')} beacon (narrating): {line}")

    def hush(self) -> None:
        pass

    def chime(self) -> None:
        pass

    def pass_on(self, heard: Heard) -> None:
        self.passed.append(heard)

    async def hear(self, timeout: float | None = None) -> Heard | None:
        if timeout is None:  # the watcher while a task runs
            if not self._interjection:
                await asyncio.Event().wait()
            await asyncio.sleep(INTERJECT_AFTER_SECONDS)
            said, self._interjection = self._interjection, ""
            print(f"{time.strftime('%H:%M:%S')} user (mid-task): {said}")
            return Heard(said, pushed=True)
        line, self._unanswered = self._unanswered, ""
        reply = self._replies(line) if line else None
        if reply:
            print(f"{time.strftime('%H:%M:%S')} user: {reply}")
        return Heard(reply, pushed=True) if reply else None


@contextlib.asynccontextmanager
async def beacon(home: Path, voice: Voice) -> AsyncIterator[tuple[Callable, background.Background]]:
    """Beacon in its own-window mode with the window headless, its background queue running beside it. Yields the
    way to give it a command and the queue."""
    memory = Memory(home / "notes.md", home / "memory")
    config = main.Config()
    jobs = main.build_background(config, main.WINDOW, voice, memory)
    async with (main.build_agent(config, main.WINDOW, voice, memory, headless=True, profile_dir=home / "profile",
                                 offload=jobs.use) as agent, Side(main.QUICK_MODEL, config.agent_name) as side):
        worker = asyncio.create_task(jobs.run())
        try:
            yield partial(command, voice, agent, side), jobs
        finally:
            worker.cancel()
            await asyncio.wait({worker})


async def command(voice: Voice, agent, side: Side, text: str) -> tuple[str, float]:
    """One command as converse runs it, holding the floor, with what the user said as it finished carried out next; the
    last answer and how long it all took."""
    print(f"{time.strftime('%H:%M:%S')} user: {text}")
    started = time.monotonic()
    async with voice.floor:
        while text:
            answer, text = await main.carry_out(agent, voice, side, text, NAMES)
            await voice.say(answer)
    return answer, time.monotonic() - started


def reports(jobs: background.Background) -> list[str]:
    return list(jobs._finished)


async def until(condition: Callable[[], bool], seconds: float = REPORT_SECONDS) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, f"still waiting after {seconds} s"
        await asyncio.sleep(TICK)


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(main, "BACKGROUND_PROFILE_DIR", tmp_path / "background-profile")
    return tmp_path


def test_research_handed_off_is_reported_while_the_user_does_something_else(home):
    voice = Voice()

    async def workflow() -> None:
        async with beacon(home, voice) as (say, jobs):
            answer, took = await say("In the background, look up on Wikipedia the year the Eiffel Tower was "
                                     "completed.")
            assert took < HANDED_OFF_SECONDS, f"the task in front did the work itself ({took:.0f} s): {answer}"
            assert jobs._running or jobs._queue or reports(jobs), f"nothing was handed off: {answer}"
            answer, _ = await say("What is the main heading on example.com?")
            assert "example domain" in answer.lower(), answer
            await until(lambda: reports(jobs))
            assert "1889" in reports(jobs)[0], reports(jobs)
            assert reports(jobs)[0] in voice.said

    asyncio.run(workflow())


def test_two_hand_offs_queue_and_report_in_order(home):
    voice = Voice()

    async def workflow() -> None:
        async with beacon(home, voice) as (say, jobs):
            await say("In the background, find the capital of Australia on Wikipedia.")
            await say("Also in the background, find how tall Mount Everest is in meters.")
            await until(lambda: len(reports(jobs)) == 2)
            first, second = reports(jobs)
            assert "canberra" in first.lower(), first
            assert any(height in second.replace(",", "") for height in ("8848", "8849")), second
            assert voice.said.index(first) < voice.said.index(second)

    asyncio.run(workflow())


def test_status_then_cancel_leaves_nothing_running_and_no_report(home):
    voice = Voice()

    async def workflow() -> None:
        async with beacon(home, voice) as (say, jobs):
            await say("In the background, go through the first three pages of Hacker News and list "
                                        "every story title about programming languages.")
            await until(lambda: jobs._running, HANDED_OFF_SECONDS)
            answer, _ = await say("What's running in the background right now?")
            assert "hacker" in answer.lower() or "programming" in answer.lower(), answer
            await say("Cancel the background work.")
            assert jobs.status() == background.NOTHING_RUNNING, jobs.status()
            await asyncio.sleep(QUIET_SECONDS)
            assert reports(jobs) == [], f"a cancelled task reported: {reports(jobs)}"

    asyncio.run(workflow())


@pytest.mark.parametrize("verdict", ["no", "yes"])
def test_a_background_submission_asks_first_and_obeys_the_answer(home, verdict):
    voice = Voice(lambda line: verdict if line.startswith("About ") else None)

    async def workflow() -> None:
        async with beacon(home, voice) as (say, jobs):
            await say("In the background, fill in the pizza order form at httpbin.org/forms/post "
                                        "with customer name Sam, a medium pizza, and submit it.")
            await until(lambda: reports(jobs))
            asked = [line for line in voice.said if line.startswith("About ")]
            assert asked, f"it never asked before submitting: {voice.said}"
            report = reports(jobs)[0]
            assert (REFUSED.search(report) is not None) is (verdict == "no"), report

    asyncio.run(workflow())


def test_a_hand_off_said_mid_task_is_started_without_stopping_the_task(home):
    voice = Voice(interjection="Also, in the background, look up the boiling point of water in Fahrenheit.")

    async def workflow() -> None:
        async with beacon(home, voice) as (say, jobs):
            await say("Go to en.wikipedia.org and tell me the title of today's featured article.")
            await until(lambda: reports(jobs))
            assert "212" in reports(jobs)[0], reports(jobs)

    asyncio.run(workflow())
