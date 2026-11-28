"""The app tools without touching the real apps: AppleScript and the running-app list are faked."""
import asyncio
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import apps


def chat(conversation: str, *members: tuple[str, str], group: str = "") -> str:
    """One line of MESSAGES_PEOPLE's output."""
    return "\t".join([conversation, group, *("".join(f"{item}|" for item in column) for column in zip(*members))])


PEOPLE = [chat("iMessage;-;+15550100", ("Mom Luu", "+15550100")),
          chat("iMessage;-;+15550111", ("Katelyn Smith", "+15550111")),
          chat("SMS;-;+15550111", ("Katelyn Smith", "+15550111")),  # the same person over SMS counts once
          chat("iMessage;-;+15550122", ("John Park", "+15550122")),
          chat("iMessage;-;+15550133", ("Jon Reyes", "+15550133")),
          chat("iMessage;-;+16135550144", ("+16135550144", "+16135550144")),
          chat("iMessage;+;chat1", ("Katelyn Smith", "+15550111"), ("Sam Lee", "+15550155")),
          chat("iMessage;+;chat2", ("Mom Luu", "+15550100"), ("Sam Lee", "+15550155"), ("John Park", "+15550122"),
               group="Family Dinner")]


@pytest.fixture
def scripts(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Every AppleScript run, as (script, *arguments); Messages has conversations with these people."""
    ran = []

    async def osascript(script: str, *arguments: str) -> str:
        ran.append((script, *arguments))
        return "\n".join(PEOPLE) + "\n" if script == apps.MESSAGES_PEOPLE else ""

    monkeypatch.setattr(apps, "osascript", osascript)
    return ran


def answering(yes: bool, asked: list[str]):
    async def confirm(question: str) -> bool:
        asked.append(question)
        return yes
    return confirm


@pytest.mark.parametrize("yes", [True, False])
def test_a_text_goes_into_the_existing_conversation_only_after_a_spoken_yes(scripts: list, yes: bool) -> None:
    """Found through Messages' own conversations: no Contacts permission, and the number the user already texts."""
    asked = []
    said = asyncio.run(apps.use("messages", {"action": "send", "to": "Mom", "text": "Running late"}, answering(yes, asked)))
    sent = [run for run in scripts if run[0] in (apps.MESSAGES_TO_CHAT, apps.MESSAGES_SEND)]
    print(said, asked, scripts)
    assert asked == ["Text Mom Luu saying: Running late?"], asked
    assert sent == ([(apps.MESSAGES_TO_CHAT, "iMessage;-;+15550100", "Running late")] if yes else []), sent
    assert said == ("Sent to Mom Luu." if yes else apps.DECLINED)
    assert not any("Contacts" in run[0] for run in scripts), "texting asked the Contacts app"


@pytest.mark.parametrize("spoken", ["kaitlan", "Caitlin", "Katelynn", "kaitlyn smith", "Kat"])
def test_a_name_spelled_or_heard_differently_still_finds_the_person_and_the_question_says_who(scripts: list,
                                                                                               spoken: str) -> None:
    asked = []
    said = asyncio.run(apps.use("messages", {"action": "send", "to": spoken, "text": "hi"}, answering(True, asked)))
    print(spoken, asked, said)
    assert asked == ["Text Katelyn Smith saying: hi?"], asked
    assert scripts[-1] == (apps.MESSAGES_TO_CHAT, "iMessage;-;+15550111", "hi"), scripts


def test_two_people_who_sound_alike_are_asked_about_rather_than_guessed(scripts: list) -> None:
    asked = []
    said = asyncio.run(apps.use("messages", {"action": "send", "to": "Jon", "text": "hi"}, answering(True, asked)))
    assert said == "Error: 'Jon' could be John Park, Jon Reyes. Ask the user which one.", said
    assert asked == [] and scripts[-1][0] == apps.MESSAGES_PEOPLE, (asked, scripts)


@pytest.mark.parametrize("spoken, asked, conversation", [
    ("family diner", "Text Family Dinner saying: hi?", "iMessage;+;chat2"),
    ("Sam and Kaitlan", "Text Katelyn Smith and Sam Lee saying: hi?", "iMessage;+;chat1"),
    ("caitlin, sam", "Text Katelyn Smith and Sam Lee saying: hi?", "iMessage;+;chat1"),
])
def test_a_group_is_found_by_its_name_or_by_exactly_the_people_in_it(scripts: list, spoken: str, asked: str,
                                                                     conversation: str) -> None:
    questions = []
    said = asyncio.run(apps.use("messages", {"action": "send", "to": spoken, "text": "hi"}, answering(True, questions)))
    print(spoken, questions, said)
    assert questions == [asked], questions
    assert scripts[-1] == (apps.MESSAGES_TO_CHAT, conversation, "hi"), scripts


def test_a_number_said_another_way_finds_the_conversation_it_already_has(scripts: list) -> None:
    asked = []
    asyncio.run(apps.use("messages", {"action": "send", "to": "613-555-0144", "text": "hi"}, answering(True, asked)))
    assert asked == ["Text +16135550144 saying: hi?"], asked
    assert scripts[-1] == (apps.MESSAGES_TO_CHAT, "iMessage;-;+16135550144", "hi"), scripts


def test_a_number_with_no_conversation_yet_starts_one(scripts: list) -> None:
    said = asyncio.run(apps.use("messages", {"action": "send", "to": "+1 555 0199", "text": "Hi"}, answering(True, [])))
    assert scripts[-1] == (apps.MESSAGES_SEND, "+1 555 0199", "Hi") and said == "Sent to +1 555 0199.", (scripts, said)


def test_an_email_address_is_used_as_given_and_the_mail_waits_for_a_yes(scripts: list) -> None:
    asked = []
    said = asyncio.run(apps.use("mail", {"action": "send", "to": "bo@example.com", "subject": "Lunch", "body": "Noon?"},
                                answering(False, asked)))
    assert asked == ["Email bo@example.com about Lunch?"] and said == apps.DECLINED and scripts == [], (asked, scripts)


def test_a_name_with_no_conversation_asks_for_a_number_rather_than_guessing(scripts: list) -> None:
    said = asyncio.run(apps.use("messages", {"action": "send", "to": "Zed", "text": "hi"}, answering(True, [])))
    assert said.startswith("Error: No conversation with 'Zed' in Messages.") and "open on the screen" in said, said
    assert "ask the user for their number" in said and scripts[-1][0] == apps.MESSAGES_PEOPLE, scripts


@pytest.mark.parametrize("spotify, script", [(True, 'tell application "Spotify" to pause'),
                                             (False, 'tell application "Music" to pause')])
def test_music_controls_spotify_when_it_is_open(monkeypatch: pytest.MonkeyPatch, scripts: list, spotify: bool,
                                                script: str) -> None:
    running = [SimpleNamespace(bundleIdentifier=lambda: apps.SPOTIFY if spotify else "com.apple.finder")]
    monkeypatch.setattr(apps, "NSWorkspace", SimpleNamespace(
        sharedWorkspace=lambda: SimpleNamespace(runningApplications=lambda: running)))
    asyncio.run(apps.use("music", {"action": "pause"}, answering(True, [])))
    assert scripts == [(script,)], scripts


def test_outside_the_app_calendar_says_so_instead_of_asking_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking for Calendar access from a process whose app declares no reason kills it outright."""
    monkeypatch.delenv(apps.IN_APP, raising=False)
    monkeypatch.setattr(apps, "_access", lambda entity: pytest.fail("asked macOS for access outside the app"))
    said = asyncio.run(apps.use("calendar", {"action": "list"}, answering(True, [])))
    assert said == f"Error: {apps.NEEDS_APP}", said


def test_in_the_app_a_bad_time_comes_back_as_an_error_before_anything_is_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(apps.IN_APP, "1")
    store = SimpleNamespace()
    monkeypatch.setattr(apps, "_access", lambda entity: store)
    said = asyncio.run(apps.use("calendar", {"action": "add", "title": "Dentist", "start": "next tuesday"},
                                answering(True, [])))
    assert said.startswith("Error: 'next tuesday' is not a time"), said


def test_a_malformed_call_comes_back_as_an_error_to_work_around(scripts: list) -> None:
    missing = asyncio.run(apps.use("messages", {"action": "send"}, answering(True, [])))
    print(missing)
    assert missing.startswith("Error:") and scripts == [], missing


def test_every_app_tool_names_its_actions_and_none_deletes() -> None:
    for tool in apps.APP_TOOLS:
        actions = tool["input_schema"]["properties"]["action"]["enum"]
        assert actions and not {"delete", "remove"} & set(actions), tool


def files(arguments: dict) -> str:
    return asyncio.run(apps.use(apps.FILES, arguments, answering(True, [])))


def test_a_long_pdf_is_read_whole_in_parts_and_each_part_says_where_the_rest_starts(tmp_path: Path) -> None:
    """The PDF read through screenshots stopped a third of the way in; the text layer has all of it."""
    lines = [f"Line {number} of the lab spec." for number in range(3000)]
    (tmp_path / "spec.txt").write_text("\n".join(lines))
    with (tmp_path / "spec.pdf").open("wb") as pdf:
        subprocess.run(["/usr/sbin/cupsfilter", str(tmp_path / "spec.txt")], stdout=pdf, stderr=subprocess.DEVNULL,
                       check=True)
    read, start = "", 0
    while True:
        part = files({"action": "read", "path": str(tmp_path / "spec.pdf"), "start": start})
        found = re.search(r"Read again with start=(\d+)", part)
        read += part.split("\n\n(This was characters")[0]
        if not found:
            break
        start = int(found.group(1))
    print(len(read), start)
    assert start, "a 3000-line PDF fit in one part, so this test no longer checks the parts"
    assert all(line in read for line in lines), [line for line in lines if line not in read][:5]


def test_a_folder_lists_newest_first_so_downloads_starts_with_the_latest(tmp_path: Path) -> None:
    for age, name in enumerate(["lab5.zip", "notes.pdf", "old"]):
        (tmp_path / name).mkdir() if name == "old" else (tmp_path / name).write_text(name)
        os.utime(tmp_path / name, (1_700_000_000 - age * 60, 1_700_000_000 - age * 60))
    (tmp_path / ".DS_Store").write_text("")
    listed = files({"action": "list", "path": str(tmp_path)}).splitlines()
    print(listed)
    assert [line.split("  ")[0] for line in listed] == ["lab5.zip", "notes.pdf", "old/"], listed


def test_moving_into_a_folder_keeps_the_name_and_never_overwrites(tmp_path: Path) -> None:
    (tmp_path / "lab5").mkdir()
    (tmp_path / "lab5" / "main.c").write_text("kept")
    (tmp_path / "main.c").write_text("new")
    (tmp_path / "Makefile").write_text("all:")
    said = files({"action": "move", "path": str(tmp_path / "Makefile"), "to": str(tmp_path / "lab5")})
    assert said == f"Moved to {tmp_path / 'lab5' / 'Makefile'}." and (tmp_path / "lab5" / "Makefile").exists(), said
    said = files({"action": "move", "path": str(tmp_path / "main.c"), "to": str(tmp_path / "lab5")})
    assert said.startswith("Error:") and "already exists" in said, said
    assert (tmp_path / "lab5" / "main.c").read_text() == "kept" and (tmp_path / "main.c").exists()


def test_every_path_in_one_trash_call_goes_without_asking_again(monkeypatch: pytest.MonkeyPatch,
                                                                tmp_path: Path) -> None:
    """Asking again for the second of two files the user named made trashing slow and repetitive."""
    trashed, asked = [], []
    monkeypatch.setattr(apps, "trash", trashed.append)  # the real one would fill the user's Trash
    said = asyncio.run(apps.use(apps.FILES, {"action": "trash", "paths": ["~/a.zip", str(tmp_path / "b")]},
                                answering(True, asked)))
    assert trashed == [Path.home() / "a.zip", tmp_path / "b"] and asked == [], (trashed, asked)
    assert said == "Moved 2 to the Trash.", said


def test_a_folder_opens_in_the_app_named(monkeypatch: pytest.MonkeyPatch) -> None:
    ran = []

    async def run(*command: str) -> str:
        ran.append(command)
        return ""

    monkeypatch.setattr(apps, "run", run)
    said = files({"action": "open", "path": "~/ece244/lab5", "app": "Cursor"})
    assert ran == [("open", "-a", "Cursor", str(Path.home() / "ece244" / "lab5"))] and "Opened" in said, ran


def test_a_missing_file_comes_back_as_an_error_to_work_around(tmp_path: Path) -> None:
    said = files({"action": "read", "path": str(tmp_path / "gone.pdf")})
    assert said == f"Error: No such file or directory: {tmp_path / 'gone.pdf'}", said


def test_only_the_whole_mac_mode_reaches_the_disk() -> None:
    """The browser modes keep uploads to the memory folder; a page's text must not be able to make them read files."""
    import mac
    assert apps.FILES not in apps.APPS and apps.FILES_TOOL in mac.TOOLS and apps.FILES_TOOL not in apps.APP_TOOLS
