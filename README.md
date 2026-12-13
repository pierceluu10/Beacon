<p align="center">
  <img src="logo.png" width="200" alt="Beacon logo: a woodcut of a block throwing a beam of light straight up, in black ink on cream paper">
</p>
<h1 align="center"><code>beacon</code></h1>
<p align="center">A voice agent for your Mac. Tell it what to do and keep working.</p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-black?style=flat-square" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/macOS-Apple%20silicon-black?style=flat-square&logo=apple" alt="macOS on Apple silicon">
  <img src="https://img.shields.io/badge/python-3.12-black?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
</p>
<p align="center">
  <a href="#install">Install</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#security">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

Beacon is a voice agent for macOS. Hold a key or say "Hey Beacon", tell it what you want, and it does it on your
Mac with the real mouse and keyboard. If you say "in the background", it does the job in a hidden browser instead,
so you can keep working, and tells you the result when you're free.

```
You:    (holding ⌥Space) "In the background, find a quiet café near the office that's open late."
Beacon: "Started that in the background."
You:    (holding ⌥Space) "Text Maya I'm running ten minutes late."
Beacon: "Text Maya: I'm running ten minutes late. Send it?"
You:    "Yes."
Beacon: "Sent."
Beacon: "Late café: Analog on Fifth is open till eleven, eight minutes' walk."
```

Everything runs on your own Mac. The background browser is a headless Chrome that uses the logins you set up in
Beacon's Chrome profile.

Beacon needs macOS on Apple silicon. You don't need any API keys: each Mac gets $1 of free use through Beacon's
server. To use your own, set `ANTHROPIC_API_KEY` (and `ELEVENLABS_API_KEY` for the voice) before starting it.

## Install

### The app

Download `Beacon.dmg` from [Releases](https://github.com/pierceluu10/Beacon/releases), drag Beacon to Applications
and open it.

Beacon isn't notarized yet, so macOS blocks it the first time. Open System Settings, go to Privacy & Security and
click **Open Anyway**. Beacon then shows one screen asking for the permissions it needs. Allow them, click Continue,
and hold ⌥Space to talk.

### From source

You need the Xcode command line tools, Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/pierceluu10/Beacon.git && cd Beacon
uv sync
uv run python main.py
```

On first launch Beacon asks for the microphone, Screen Recording and Accessibility, all for the terminal you ran it
from. Allow each one, then quit and reopen the terminal, because macOS only applies Screen Recording after a
restart. Start Beacon again and hold ⌥Space to talk.

## Usage

### Talking to it

There are two ways to get its attention:

- Hold ⌥Space, speak, and let go. You can change the key in Settings. Pressing it while Beacon is talking cuts it
  off.
- Say "Hey Beacon" followed by the command. Or say the name alone, wait for the chime, then speak. You can turn the
  wake word off in the menu or in Settings, which keeps the microphone closed until you hold the key.

After Beacon answers, you have 8 seconds to follow up without the key or the name. **Listen after answering** in
Settings changes that (3 to 30 seconds) or turns it off.

It keeps listening while it works. You can ask what it's doing ("what are you seeing?"), change the task ("make it
Saturday") or stop it ("stop", "never mind").

### What it can do

In front of you, Beacon works in any app by taking screenshots and using the mouse and keyboard. A few things it
does directly, without touching the screen, so they take about a second:

- Calendar, Reminders, Notes, Music or Spotify, Messages, Mail and the volume. It reads texts and emails back to
  you and waits for a yes before sending.
- Files, in Whole Mac mode: it can find what you just downloaded, move it, trash it, open a folder in your editor,
  and read PDFs and documents.

### Background work

Say "in the background" with a request, or add one mid-task ("also, in the background, look up…"). Background
tasks run one at a time in a headless Chrome. They can use the app tools above (calendar, reminders, messages and so
on) but can't see your screen or your files.

- Results are spoken as "title: result" once you're free. Beacon won't interrupt you while you're talking, while a
  task is running in front of you, or during the follow-up window after an answer.
- Questions wait the same way. If you answer one with a new command ("Hey Beacon, open Spotify"), that runs first
  and the question comes back afterwards. Answering "stop" stops that task.
- Ask "what's running in the background?" to hear what's running, what's queued and the recent results. Say
  "cancel the background work" to stop it all.
- Background work uses the logins in `~/.beacon/chrome-profile`, the same profile as **Separate Chrome window**
  mode. While that mode has the window open, it uses `~/.beacon/background-profile` instead.

### Where it works

You pick one of three modes in Settings:

- **Whole Mac** (default): any app on the main display, through screenshots and the real mouse and keyboard. Every
  step sends a screenshot to Claude. Apart from texts and emails, there's no spoken confirmation in this mode, so it
  will send and buy things if you ask it to.
- **Separate Chrome window**: a Chrome with its own profile at `~/.beacon/chrome-profile`. Log in to sites there
  once. If your everyday Chrome is in front and you ask "what is this page about?", Beacon opens the same address
  in its own window.
- **My Chrome** (opt-in): a tab in the Chrome you already use, with all your logins. Install the
  [Playwright Extension](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm),
  put its token in `~/.beacon/config.toml` as `extension_token = "..."`, and `chmod 600` that file. The token lets
  any program on your Mac attach to your Chrome, so replace it if it leaks.

### The menu bar

The icon shows a microphone while Beacon hears you, pulsing dots while it works and a waveform while it talks. It
dims when Beacon is off. The menu has the wake-word switch, Settings, Turn Off and Quit.

Settings has the push-to-talk key, the mode, Memory, permissions and Open at login. Your choices are saved in
`~/.beacon/settings.json`.

### Memory

**Memory** in Settings opens two things: notes about you (`~/.beacon/memory.md`) and a folder of files
(`~/.beacon/memory/`; PDFs, images and text are read). Beacon reads both at the start of each conversation. In the
browser modes, the memory folder is also the only place it can upload files from.

Don't put passwords in memory.

## Configuration

These are optional and go in `~/.beacon/config.toml`:

| Key | Meaning |
|---|---|
| `agent_name` | The name it answers to (default `Beacon`). |
| `wake_aliases` | Other spellings the speech recogniser hears for that name, like `["Bacon"]`. |
| `blocked_hosts` | Sites it may never open, like `["bank.example.com"]`. Subdomains count too. |
| `extension_token` | For **My Chrome** mode (see above). |

## Security

Beacon acts with your accounts. In the browser modes, every action is checked in code before it runs, so safety
doesn't depend on the model behaving. Whole Mac mode doesn't have these checks, apart from the spoken yes before a
text or email.

- **It asks before anything irreversible.** Before a click or Enter that submits, sends, pays, books, posts,
  deletes or creates an account, and before any step on a checkout or payment page, Beacon asks out loud. Only a
  plain "yes" goes ahead. Silence counts as no. The rules are in [`gate.py`](gate.py).
- **It checks the real page.** [`inspect.js`](inspect.js) runs in the page and reads the element the action would
  hit, including labels set with CSS, `aria-label` and `title`. The model's description of the page isn't trusted.
- **It won't type secrets.** Password, card, CVV, PIN and verification-code fields are detected, and Beacon refuses
  to type into them. You fill those in yourself. What you type there is replaced with `(hidden)` before the page is
  sent to Claude.
- **It only opens public web addresses.** Plain `http(s)` only, and nothing that resolves to your machine or a
  private network. `blocked_hosts` adds your own list, and `linkedin.com` is always blocked. If a link or redirect
  lands on a blocked site, the page is closed.
- **It can't roam your files.** Uploads come only from the memory folder, and saving pages to disk is refused.
- **Speech recognition is local.** It runs on your Mac with Moonshine. Only the text of what you said is sent to
  Claude.
- **No keys on your Mac.** On the free credit, the Claude and ElevenLabs keys stay on Beacon's server
  ([`supabase/functions/beacon`](supabase/functions/beacon)). The server knows each Mac only by a random ID stored
  in `~/.beacon/device`. It allows only Beacon's two models and one voice, and it stops each Mac at $1 of Claude and
  30,000 characters of speech.

To report a security problem, see [CONTRIBUTING.md](CONTRIBUTING.md#reporting-bugs-and-security-issues).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, tests and a map of the code.

## License

[MIT](LICENSE)
