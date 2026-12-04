"""Beacon: say its name or hold the push-to-talk key, speak, and watch it use your computer."""
import asyncio
import itertools
import sys
import time
import tomllib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, fields
from functools import partial
from pathlib import Path

import anthropic
import httpx2
import sounddevice
from mcp import MCPError

import credit
import timing
from agent import CACHED, Agent, Ask, BrowserClosedError, BrowserLostError, BrowserStartError, Confirm, Offload
from background import BACKGROUND_NOTE, Background, CommandFirst
from mac import MacAgent, MacPermissionError, request_permissions
from memory import Memory
from mouth import SPEAKING_STYLE, Mouth
from side import CHANGE, STOP, Side
from voice import FOLLOW_UP_SECONDS, Ears, Heard, MicrophoneSilentError, is_dismissal, is_stop, parse_yes_no, wake_command

HOME = Path("~/.beacon").expanduser()
CONFIG_PATH = HOME / "config.toml"
MEMORY_NOTES = HOME / "memory.md"
MEMORY_FOLDER = HOME / "memory"  # also the only folder the browser modes may upload from
PROFILE_DIR = HOME / "chrome-profile"
BACKGROUND_PROFILE_DIR = HOME / "background-profile"  # for background work while the separate window has the profile
MODEL = "claude-haiku-5-5"
QUICK_MODEL = "claude-haiku-5-5"  # the greeting and replies while a task runs
STT_MODEL = "MEDIUM_STREAMING"
CONTINUATION_SECONDS = 0.8  # a pause mid-sentence puts 0.47 to 0.52 s between its two transcripts; 0.6 missed some under load
CONFIRM_SECONDS = 8
CONFIRM_ATTEMPTS = 2
ASK_SECONDS = 180
FORGET_AFTER_SECONDS = 600
ALWAYS_BLOCKED_HOSTS = frozenset({"linkedin.com"})  # its terms forbid automating it; added to any blocked_hosts in the config
ACKNOWLEDGE_AFTER_SECONDS = 0.4  # long enough to skip it when the work is already done, short enough to feel instant
QUESTION_STARTS = ("what", "when", "where", "who", "which", "how", "why", "is ", "are ", "does ", "did ")
ACKNOWLEDGEMENTS = ("Let me check.", "Looking now.", "One sec.")  # questions only: "On it." before a command felt awkward
STOPPED = "Stopped."
CONFIRM_RETRY = "Sorry, yes or no?"
CRASHED = "Something broke and I have to quit. The details are in the terminal."
NO_MICROPHONE = "I can't hear the microphone. Allow it for this terminal in System Settings, then start me again."
OUT_OF_CREDIT = "You've used your free dollar of Beacon. Want me to ask Pierce for more?"
CREDIT_ASKED = "Done. Pierce will see your request."
CREDIT_ALREADY_ASKED = "You've already asked for more. Pierce has your note."
CREDIT_NOT_ASKED = "Okay. Set your own ANTHROPIC_API_KEY to keep going."
CREDIT_REQUEST_FAILED = "I couldn't send that. Try again later."
SPOKEN_ERRORS: dict[type[Exception], str] = {  # most specific first
    anthropic.AuthenticationError: "The Anthropic API key was rejected.",
    anthropic.RateLimitError: "Anthropic is busy. Try again in a minute.",
    anthropic.OverloadedError: "Anthropic is busy. Try again in a minute.",
    anthropic.APIConnectionError: "I can't reach Anthropic.",
    anthropic.APIStatusError: "Anthropic returned an error, so I stopped.",
    BrowserClosedError: "The browser window was closed, so I stopped.",
    BrowserStartError: "I couldn't open Chrome. The reason is in the terminal.",
    BrowserLostError: "The browser stopped responding, so I stopped and restarted it.",
    MCPError: "The browser stopped responding, so I stopped.",
    MacPermissionError: "I need permission to see and control the screen. Allow it in my Settings, under Permissions.",
    MicrophoneSilentError: NO_MICROPHONE,
    sounddevice.PortAudioError: NO_MICROPHONE,
}
WINDOW, CHROME, MAC = "window", "chrome", "mac"  # what it works in: its own Chrome window, your Chrome, or the whole Mac
# The public prompts, for running on your own key; on Beacon's server its own stored prompts take their place
PUBLIC_PROMPTS = {"browser": Path(__file__).with_name("prompt.txt").read_text(),
                  "mac": Path(__file__).with_name("mac_prompt.txt").read_text()}
HIDDEN_PROMPT = "<beacon:{name}>"
SETTINGS = ("Your name is {agent_name}; never say it. Everything you write reaches the user through text-to-speech.\n"
            "- When a request needs actions, begin your first reply with one short line, under 10 words, saying what you "
            "are about to do, alongside your first actions. It is spoken at once; later text sent with actions is not.\n"
            "- Your final message is under 35 words: at most two short plain sentences, no markdown, lists or addresses.\n"
            "- For the calendar, reminders, notes, music, texts, email, volume and opening apps, use their own tools: "
            "they answer at once, where the screen or browser takes many steps.\n"
            "- {speaking_style}\n"
            "- The user's files are in {memory_folder}.")


class ConfigError(ValueError):
    """config.toml has a key this program does not know."""


@dataclass(frozen=True)
class Config:
    agent_name: str = "Beacon"
    wake_aliases: list[str] = field(default_factory=list)
    blocked_hosts: list[str] = field(default_factory=list)
    extension_token: str = ""  # for CHROME: the Playwright Extension's token

    @property
    def names(self) -> tuple[str, ...]:
        return (self.agent_name, *self.wake_aliases)


def load_config(path: Path = CONFIG_PATH) -> Config:
    values = tomllib.loads(path.read_text()) if path.exists() else {}
    unknown = set(values) - {known.name for known in fields(Config)}
    if unknown:
        raise ConfigError(f"Unknown keys in {path}: {sorted(unknown)}")
    return Config(**values)


_acknowledgements = itertools.cycle(ACKNOWLEDGEMENTS)


def acknowledgement(command: str) -> str | None:
    """A short line said at once when the user asks a question, so they know they were heard; taking turns so it does
    not sound canned. A command gets none: its first spoken step says what Beacon is doing."""
    return next(_acknowledgements) if command.lower().startswith(QUESTION_STARTS) else None


def spoken_error(error: Exception) -> str:
    return next(line for kind, line in SPOKEN_ERRORS.items() if isinstance(error, kind))


async def hear_whole(ears: Ears, first: str | None) -> str | None:
    """first plus whatever follows right away, so a pause in the middle of a sentence does not cut it in two."""
    while first is not None and (more := await ears.hear(CONTINUATION_SECONDS)):
        if is_stop(more):
            return more  # a change of mind, not the rest of the sentence
        first = f"{first} {more}".strip()
    return first


def addressed(heard: Heard, names: tuple[str, ...]) -> str | None:
    """The command in an utterance meant for Beacon ("" for its name alone), or None when it was not addressed. Holding the
    push-to-talk key addresses it without the name."""
    command = wake_command(heard, names)
    return str(heard) if command is None and heard.pushed else command


def new_command(answer: Heard, names: tuple[str, ...], yes_no: bool) -> bool:
    """Whether the answer to a background question is a new command for Beacon instead: said with its name, or with the
    key held when the question wanted a yes or a no, and neither a yes nor a no."""
    command = wake_command(answer, names)
    if command is None:
        return yes_no and answer.pushed and parse_yes_no(answer) is None
    return parse_yes_no(command) is None  # the name alone too: a wake, with the command to follow


async def answer_to(ears: Ears, question: str, seconds: float, names: tuple[str, ...], yielding: bool = False,
                    yes_no: bool = False) -> str | None:
    """The spoken answer to question. When yielding (a background question) a new command is passed on to the
    conversation instead, and CommandFirst raised so the question is asked again later."""
    await ears.say(question)
    answer = await ears.hear(seconds)
    if answer and is_stop(answer, names):
        raise asyncio.CancelledError  # "stop" as an answer ends the whole task, not just this step
    if answer and yielding and new_command(answer, names, yes_no):
        ears.pass_on(answer)
        raise CommandFirst
    return answer


async def confirm(ears: Ears, question: str, names: tuple[str, ...], yielding: bool = False) -> bool:
    """Ask out loud and return True only on a clear spoken yes; silence and no both mean no."""
    for attempt in range(CONFIRM_ATTEMPTS):
        answer = await answer_to(ears, CONFIRM_RETRY if attempt else question, CONFIRM_SECONDS, names, yielding, True)
        verdict = parse_yes_no(wake_command(answer, names) or answer) if answer else False  # "Beacon, yes" is a yes
        if verdict is not None:
            return verdict
    return False


async def ask(ears: Ears, question: str, names: tuple[str, ...], yielding: bool = False) -> str | None:
    return await hear_whole(ears, await answer_to(ears, question, ASK_SECONDS, names, yielding))


async def command_after_name(ears: Ears) -> str | None:
    """After the name alone: a chime, then the command, with the microphone open for it."""
    ears.chime()
    return await hear_whole(ears, await ears.hear(FOLLOW_UP_SECONDS))


async def listen_while_working(ears: Ears, agent: Agent | MacAgent, side: Side, stop: Callable[[str], None],
                               names: tuple[str, ...], in_hand: list[str]) -> None:
    """Hear the user during a task: "stop" stops it at once; anything else said to Beacon gets a quick spoken reply about
    the task, and changes or stops it when that is what they want. in_hand holds words still being dealt with, which
    the task may finish before."""
    while True:
        heard = await ears.hear()
        if is_stop(heard, names):  # with or without the name, anywhere: there is no time to say it first
            stop(STOPPED)
            continue
        said = addressed(heard, names)
        if said is None or not said and not (said := await command_after_name(ears)):
            continue
        if is_stop(said, names):
            stop(STOPPED)
            continue
        in_hand.append(said)
        reply = await side.reply(said, agent.task, agent.steps, await agent.view())
        in_hand.remove(said)
        if reply.then == STOP:
            stop(reply.say)
            continue
        if reply.then == CHANGE:
            agent.tell(said)
        await ears.say(reply.say)


async def offer_more_credit(ears: Ears, names: tuple[str, ...]) -> str:
    """Once this Mac's free credit is spent: offer to ask the owner for more, once, and say how it went."""
    if not await confirm(ears, OUT_OF_CREDIT, names):
        return CREDIT_NOT_ASKED
    try:
        return CREDIT_ASKED if await credit.ask_for_more() else CREDIT_ALREADY_ASKED
    except httpx2.HTTPError as error:
        print(repr(error), file=sys.stderr)
        return CREDIT_REQUEST_FAILED


async def carry_out(agent: Agent | MacAgent, ears: Ears, side: Side, command: str,
                    names: tuple[str, ...]) -> tuple[str, str | None]:
    """Run one command to a sentence worth speaking, whatever happens, and what the user said meanwhile that the task
    ended before taking in: that is the next command."""
    stopped: list[str] = []  # what to say when the user stops the task
    in_hand: list[str] = []

    def stop(line: str) -> None:
        stopped.append(line)
        work.cancel()

    timing.command.set(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {command}")  # the tasks below inherit it
    work = asyncio.create_task(agent.run(command))
    line = acknowledgement(command)
    acknowledging = line and asyncio.get_running_loop().call_later(ACKNOWLEDGE_AFTER_SECONDS, ears.say_later, line)
    watcher = asyncio.create_task(listen_while_working(ears, agent, side, stop, names, in_hand))
    ears.working = True
    try:
        answer = await work
        return answer, " ".join([*agent.untold(), *in_hand]) or None
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():  # Ctrl-C cancels this task, a spoken stop only the work
            raise
        return (stopped[0] if stopped else STOPPED), None
    except MCPError:  # any other browser server failure: main() says so once and quits
        raise
    except tuple(SPOKEN_ERRORS) as error:
        print(repr(error), file=sys.stderr)
        if credit.out_of_credit(error):
            return await offer_more_credit(ears, names), None
        if isinstance(error, BrowserLostError):
            await agent.restart()  # here, in the conversation's task, which entered the agent
        return spoken_error(error), None
    finally:
        if acknowledging:
            acknowledging.cancel()
        ears.working = False
        ears.hush()  # a line the task queued to speak is out of date once it ends
        watcher.cancel()
        work.cancel()


async def converse(ears: Ears, agent: Agent | MacAgent, side: Side, memory: Memory, config: Config) -> None:
    names = config.names
    clock = asyncio.get_running_loop().time
    last_command, remembered = clock(), memory.stamp()
    while True:
        heard = await ears.hear()
        command = addressed(heard, names)
        if command is None:
            continue
        async with ears.floor:  # background work speaks and asks only between conversations
            if not heard.pushed:  # a held key already brings the whole utterance
                command = await hear_whole(ears, command)
            while command is not None and not is_dismissal(command, names):
                if not command:
                    command = await command_after_name(ears)
                    continue
                if clock() - last_command > FORGET_AFTER_SECONDS or memory.stamp() != remembered:
                    agent.forget()  # a new conversation, which reads the memory afresh
                    remembered = memory.stamp()
                answer, late = await carry_out(agent, ears, side, command, names)
                await ears.say(answer)
                last_command = clock()
                if late:  # said as the task was finishing: carried out next, as if said just after
                    command = late
                    continue
                if not ears.follow_up or await agent.media_playing():  # a playing video would be heard as follow-ups
                    break
                follow_up = await ears.hear(ears.follow_up)
                command = (addressed(follow_up, names) if follow_up and follow_up.pushed
                           else await hear_whole(ears, follow_up))
                if command and wake_command(command, names) == "":
                    command = ""  # the name alone in the follow-up window is a wake, not a command


def system_prompt(name: str, agent_name: str, memory_folder: Path) -> list[dict]:
    """The prompt, then this user's settings, cached together. On Beacon's server a marker stands in for the prompt, so
    its text never reaches this Mac."""
    prompt = HIDDEN_PROMPT.format(name=name) if credit.hosted() else PUBLIC_PROMPTS[name]
    settings = SETTINGS.format(agent_name=agent_name, speaking_style=SPEAKING_STYLE, memory_folder=memory_folder)
    return [{"type": "text", "text": prompt}, {"type": "text", "text": settings, "cache_control": CACHED}]


def build_agent(config: Config, mode: str, ears: Ears, memory: Memory, headless: bool = False,
                profile_dir: Path = PROFILE_DIR, offload: Offload | None = None) -> Agent | MacAgent:
    profile_dir.mkdir(parents=True, exist_ok=True)
    memory.folder.mkdir(parents=True, exist_ok=True)
    system = system_prompt("mac" if mode == MAC else "browser", config.agent_name, memory.folder)
    asking = partial(ask, ears, names=config.names)
    if mode == MAC:
        return MacAgent(MODEL, memory, system, partial(confirm, ears, names=config.names), asking, ears.say_later,
                        offload=offload)
    return Agent(MODEL, profile_dir, memory, system, frozenset(config.blocked_hosts) | ALWAYS_BLOCKED_HOSTS,
                 partial(confirm, ears, names=config.names), asking, ears.say_later, headless,
                 config.extension_token if mode == CHROME else "", offload=offload)


def build_background_agent(config: Config, mode: str, memory: Memory, confirm: Confirm, ask: Ask) -> Agent:
    """A browser nobody sees, for one background task. It shares the separate window's profile and logins unless that
    window is open in front."""
    profile_dir = BACKGROUND_PROFILE_DIR if mode == WINDOW else PROFILE_DIR
    profile_dir.mkdir(parents=True, exist_ok=True)
    system = [*system_prompt("browser", config.agent_name, memory.folder), {"type": "text", "text": BACKGROUND_NOTE}]
    return Agent(MODEL, profile_dir, memory, system, frozenset(config.blocked_hosts) | ALWAYS_BLOCKED_HOSTS,
                 confirm, ask, lambda line: None, headless=True)


def build_background(config: Config, mode: str, ears: Ears, memory: Memory) -> Background:
    return Background(partial(build_background_agent, config, mode, memory), ears.floor, ears.say,
                      partial(confirm, ears, names=config.names, yielding=True),
                      partial(ask, ears, names=config.names, yielding=True), spoken_error, tuple(SPOKEN_ERRORS))


async def alongside(conversation: Awaitable[None], worker: Awaitable[None]) -> None:
    """Run both until either fails (neither ends otherwise), then stop the other."""
    tasks = {asyncio.ensure_future(conversation), asyncio.ensure_future(worker)}
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        done.pop().result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks)  # the background browser closes before Beacon does


async def main(started: Callable[[Ears], None] = lambda ears: None, mode: str = MAC, wake: bool = True) -> None:
    """Run until cancelled. started receives the Ears once the microphone is ready; mode is what it works in and wake
    whether it listens for its name (both are the menu bar's switches)."""
    config = load_config()
    memory = Memory(MEMORY_NOTES.resolve(), MEMORY_FOLDER.resolve())
    request_permissions()  # every macOS prompt at once, on the first launch, rather than one per failure later
    async with Mouth() as mouth:
        preparing = asyncio.create_task(mouth.prepare([*ACKNOWLEDGEMENTS, STOPPED, CONFIRM_RETRY]))
        try:
            async with Ears(STT_MODEL, list(config.names), mouth, wake) as ears:
                background = build_background(config, mode, ears, memory)
                async with (build_agent(config, mode, ears, memory, offload=background.use) as agent,
                            Side(QUICK_MODEL, config.agent_name) as side):
                    started(ears)
                    try:
                        greeting, _ = await asyncio.gather(side.greet(memory.notes()), agent.warm_up())
                    except anthropic.APIStatusError as error:
                        if not credit.out_of_credit(error):
                            raise
                        await ears.say(await offer_more_credit(ears, config.names))
                        return
                    await ears.say(greeting)
                    await alongside(converse(ears, agent, side, memory, config), background.run())
        except tuple(SPOKEN_ERRORS) as error:  # startup failures and a browser lost between commands; carry_out speaks the rest
            await mouth.speak(spoken_error(error))
            raise SystemExit(repr(error)) from error  # a string code is printed to the terminal and exits with status 1
        except Exception:
            await mouth.speak(CRASHED)
            raise
        finally:
            preparing.cancel()


if __name__ == "__main__":
    from menubar import run  # imported here so tests and other callers of main() never load AppKit
    run()
