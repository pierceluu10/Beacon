<p align="center">
  <img src="logo.png" width="96" alt="Beacon logo: a woodcut of a block throwing a beam of light straight up, in black ink on cream paper">
</p>
<h1 align="center"><code>beacon</code></h1>
<p align="center"><b>Say it. Keep working. Beacon handles it in the background.</b></p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/macOS-Apple%20silicon-lightgrey" alt="macOS on Apple silicon">
  <img src="https://img.shields.io/badge/python-3.12-blue" alt="Python 3.12">
</p>

Beacon is a voice agent for macOS that you hand work to. Hold a key or say "Hey Beacon" and say what you want.
Say "in the background" and it works in a browser of its own, out of sight, while you carry on. It tells you the
result when you're free, and if it has a question, it waits until you are. Anything else it does in front of you,
on your screen, in any app, with the real mouse and keyboard.

```
You:    (holding ⌥Space) "In the background, find a quiet café near the office that's open late."
Beacon: "Started that in the background."
You:    (holding ⌥Space) "Text Maya I'm running ten minutes late."
Beacon: "Text Maya: I'm running ten minutes late. Send it?"
You:    "Yes."
Beacon: "Sent."
Beacon: "Late café: Analog on Fifth is open till eleven, eight minutes' walk."
```

No VMs, no cloud desktops, no setup: the background is a headless Chrome on your own Mac, signed in where you
signed in.

## Features

- **Background work**: "in the background, …" runs in a browser of its own while you keep going, one task after
  another. Results and questions wait until you're free, so it never talks over you. Ask "what's running?" or say
  "cancel the background work".
- **Any app, real input**: screenshots plus the real mouse and keyboard, or a Chrome window it drives directly.
- **Your apps directly**: Calendar, Reminders, Notes, Music or Spotify, Messages, Mail and volume in a second or
  less, no clicking. Texts and emails are read back for a spoken yes before they go.
- **Files without Finder** (Whole Mac): finds what you just downloaded, moves it, trashes it, opens a folder in
  your editor, and reads whole PDFs and documents.
- **Answers out loud at once** in the same voice, then gets to work.
- **Talk over it**: ask, redirect or stop mid-task; it listens while it works and while it speaks.
- **Spoken yes before anything irreversible** in the browser modes, checked in code against the real page.
- **Local speech recognition** with Moonshine; nothing you say leaves the Mac except the command text.
- **Memory**: notes and files about you, read at the start of every conversation.
- **Native Mac app**: one setup screen for every permission, and a short Settings window.

## Quick start

No API keys needed. macOS on Apple silicon.

**The app**: download `Beacon.dmg` from [Releases](https://github.com/pierceluu10/Beacon/releases), drag Beacon to
Applications and open it. It is not notarized yet, so the first time macOS blocks it: open System Settings, Privacy
and Security, and click **Open Anyway**. Beacon then shows one screen that asks for every permission it needs.
Allow them, click Continue, and **hold ⌥Space** to talk.

**From source** (needs the Xcode command line tools, Python 3.12 and [uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/pierceluu10/Beacon.git && cd Beacon
uv sync
uv run python main.py
```

On first launch Beacon asks for everything it needs at once: the microphone, Screen Recording and Accessibility,
all for the terminal you ran it from. Allow each one, quit and reopen the terminal (macOS applies Screen Recording
only after a restart), and start Beacon again. Then **hold ⌥Space** (default key) and talk.

## Usage

### Talking to it

- **Push to talk**: hold ⌥Space (the default; change it in Settings), speak, let go. Pressing it while Beacon talks cuts it off.
- **"Hey Beacon"**: say the name and the command, or the name, wait for the chime, then speak. Works while it is
  talking too. Turn it off in the menu or Settings to keep the microphone closed until you hold the key.

After an answer you have 8 seconds to follow up without either; **Listen after answering** in Settings turns
this off or sets the length (3 to 30 seconds). Mid-task you can **ask** ("what are you
seeing?"), **redirect** ("make it Saturday") or **stop** ("stop", "never mind").

### Background work

Say "in the background" with a request, or mid-task ("also, in the background,
look up…"), and it is queued. Tasks run one at a time in a headless Chrome with the app tools (calendar, reminders,
messages and so on). They can't see your screen or your files.

- **Reports** are spoken as "title: result" once you're free: not while you're talking, while a task in front runs,
  or during the follow-up window after an answer.
- **Questions** wait the same way, and the same spoken yes guards anything irreversible. If you answer with a new
  command instead ("Hey Beacon, open Spotify"), that runs first and the question comes back afterwards. Answering
  "stop" stops that background task.
- **Ask** "what's running in the background?" for what is running, what is queued and the recent results. Say
  "cancel the background work" to stop it all and drop the queue.
- **Logins**: background work uses the **Separate Chrome window** profile (`~/.beacon/chrome-profile`), so sites you
  signed into there work. In that mode the window itself has the profile, so background work uses
  `~/.beacon/background-profile` instead.

### The menu bar

The mark shows a microphone while it hears you, pulsing dots while it works, a waveform while it talks, and dims
when off. The menu holds the wake-word switch, Settings, Turn Off and Quit. **Settings** holds the push-to-talk key,
where it works (**Whole Mac**, **My Chrome** or **Separate Chrome window**), Memory, permissions and Open at login.
Choices are saved in `~/.beacon/settings.json`.

### Memory

**Memory** (in Settings) opens notes (`~/.beacon/memory.md`: who you are, how you like things done) and files
(`~/.beacon/memory/`: PDFs, images and text are read). Both go into each new conversation. In the browser modes the
memory folder is the only place uploads come from. Never put passwords in memory.

### Where it works

- **Whole Mac** (default): screenshots plus the real mouse and keyboard, in any app, main display only. No spoken
  confirmation: it does what you ask, including sending and buying. Every step sends a screenshot to Claude.
- **Separate Chrome window**: its own profile at `~/.beacon/chrome-profile`; log in to sites there once. With your
  everyday Chrome in front, "Hey Beacon, what is this page about?" opens the same address in its window.
- **My Chrome** (opt-in): a tab in the Chrome you already use, with every login in reach. Install the
  [Playwright Extension](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm),
  put its token in `~/.beacon/config.toml` as `extension_token = "..."`, and `chmod 600` that file. The token lets any program
  on this Mac attach to your Chrome, so rotate it if it leaks.

## Configuration

Optional, in `~/.beacon/config.toml`:

| Key | Meaning |
|---|---|
| `agent_name` | The name it answers to (default `Beacon`). |
| `wake_aliases` | Other spellings the speech recogniser hears for that name, like `["Bacon"]`. |
| `blocked_hosts` | Sites it may never open, like `["bank.example.com"]`; subdomains count too. |
| `extension_token` | For **My Chrome** (above). |

## Security

Beacon acts with your accounts, so the browser modes check every action in code before it runs, rather than
trusting the model:

- **A spoken yes before anything irreversible.** [`gate.py`](gate.py) `judge()` asks out loud before a click or
  Enter that submits, sends, pays, books, posts, deletes, finishes or creates an account, and before any step on
  a checkout or payment page whatever the button says (`_purchase()`). Only a plain "yes" goes ahead; silence is
  no.
- **It judges the real page, not the model's description.** [`inspect.js`](inspect.js) runs in the page and reads
  the element the action would hit, including names drawn with CSS, `aria-label` and `title`.
- **No secrets.** Password, card, CVV, PIN and verification-code fields are recognised by type, autocomplete,
  name and label, and typing into them is refused; you fill those in yourself. Whatever you type there is replaced
  with `(hidden)` before the page is sent to the API (`SECRET_VALUES_JS` in [`agent.py`](agent.py), using the same
  rule).
- **Only public web addresses.** `url_refusal()` in [`gate.py`](gate.py) allows plain `http(s)` only and refuses
  any site name that resolves to this machine or a private network. `blocked_hosts` adds your own no-go sites;
  `linkedin.com` is always blocked (`ALWAYS_BLOCKED_HOSTS` in [`main.py`](main.py)). A link or redirect that lands
  on a blocked site closes the page (`LANDED_BLOCKED` in [`agent.py`](agent.py)).
- **Files stay put.** Uploads come only from the memory folder (the browser server's working directory in
  [`agent.py`](agent.py)), and saving pages to files is refused (`FILE_REFUSAL`).
- **Speech stays local.** Recognition runs on this Mac with Moonshine ([`voice.py`](voice.py)); only the text of
  what you said reaches Claude.
- **No keys on your Mac.** The Claude and ElevenLabs keys live on Beacon's server
  ([`supabase/functions/beacon`](supabase/functions/beacon)), which knows each Mac only by a random id
  (`~/.beacon/device`, [`credit.py`](credit.py)), allows only Beacon's two models, caps each request, and stops at
  $1 per Mac.

## Architecture

| File | Job |
|---|---|
| `main.py` | Configuration and the conversation loop, including listening while a task runs. |
| `credit.py` | The free credit: this Mac's id, Claude through Beacon's server, and the request for more. |
| `supabase/functions/beacon` | Beacon's server: holds the keys, counts each Mac's Claude spend and ElevenLabs characters, records requests for more credit. |
| `voice.py` | Moonshine speech-to-text on the microphone, push-to-talk, and wake / yes / no / stop parsing. |
| `mouth.py` | Speech out: the ElevenLabs voice through Beacon's server, or macOS `say` if that fails. |
| `side.py` | The fast model behind the greeting and the quick replies mid-task. |
| `background.py` | The background queue: one task at a time in a headless browser, with reports and questions held until the user is free. |
| `memory.py` | Turns your notes and memory files into the first message of a conversation. |
| `apps.py` | Calendar, Reminders, Notes, Music, Messages, Mail, volume and (in Whole Mac) files, without the screen; texts and emails wait for a spoken yes. |
| `timing.py` | Records how long each step of a command takes to `~/.beacon/trace.jsonl`; `uv run python timing.py` sums it up. |
| `agent.py` | Claude driving Chrome through the Playwright MCP server. |
| `gate.py` | The rules for what needs a spoken yes and what is refused. |
| `inspect.js` | Runs in the page to describe the element a click or key press would hit, so the gate judges the real DOM, not the model's description. |
| `everyday.py` | Reads the address and title of the front tab of your everyday Chrome when that Chrome is the app in front. |
| `front_tab.js` | The macOS script `everyday.py` runs. It addresses the Chrome in front by process id, because every Chrome answers to the same name. |
| `menubar.py`, `app/`, `mark.png` | The menu bar item, onboarding, Settings, the key recorder and the Memory window: native Swift, compiled on first run from a clone (needs `xcode-select --install`), or Beacon.app's own executable. |
| `mac.py` | The whole-Mac mode: screenshots, mouse and keyboard through Anthropic's computer toolset. |
| `prompt.txt`, `mac_prompt.txt` | Short public prompts, for local testing with your own `ANTHROPIC_API_KEY`. On Beacon's free credit the server uses Beacon's own prompts instead. |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
