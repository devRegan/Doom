# Doom

Doom is a floating AI desktop companion for Linux, built with PySide6. It stays on top of your desktop, chats through an OpenAI-compatible model, and can help with everyday desktop tasks using tools you control.

## Character gallery

Doom Robot is the default character. Choose another companion in the app to change its appearance, greeting, and conversational personality.

<p align="center">
  <img src="assets/doom.svg" width="160" alt="Doom Robot, the default companion">
  <br>
  <strong>Default — Doom Robot</strong>
</p>

The following previews show the other available characters:

<table>
  <tr>
    <td align="center"><img src="assets/characters/ai_companion_character/screen.png" width="150" alt="Kori the Fox"><br><strong>Kori the Fox</strong></td>
    <td align="center"><img src="assets/characters/jellyfish_companion/screen.png" width="150" alt="Jellyfish"><br><strong>Jellyfish</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/characters/moss_frog_companion/screen.png" width="150" alt="Moss Frog"><br><strong>Moss Frog</strong></td>
    <td align="center"><img src="assets/characters/octopus_companion/screen.png" width="150" alt="Octopus"><br><strong>Octopus</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/characters/owl_scholar_companion/screen.png" width="150" alt="Owl Scholar"><br><strong>Owl Scholar</strong></td>
    <td align="center"><img src="assets/characters/pufferfish_companion/screen.png" width="150" alt="Pufferfish"><br><strong>Pufferfish</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/characters/red_panda_companion/screen.png" width="150" alt="Red Panda"><br><strong>Red Panda</strong></td>
    <td align="center"><img src="assets/characters/seahorse_companion/screen.png" width="150" alt="Seahorse"><br><strong>Seahorse</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/characters/shiba_companion/screen.png" width="150" alt="Shiba"><br><strong>Shiba</strong></td>
    <td align="center"><img src="assets/characters/squirrel_companion/screen.png" width="150" alt="Squirrel"><br><strong>Squirrel</strong></td>
  </tr>
</table>

## Features

### Companion and chat

- A frameless, transparent, always-on-top companion with animated idle, waving, walking, thinking, talking, curious, happy, error, and sleep states.
- Ten illustrated companions in addition to Doom Robot. Each has its own expressions, movement, greeting, and response style.
- Chat with streamed responses, saved local conversation history, and a stop button for in-progress requests.
- Swiss Grid light and Swiss Noir yellow dark chat themes, switchable in Settings.
- Ask Doom to inspect the screen or active window, summarize what it sees, or suggest ideas.
- The companion's right-click menu keeps Safe Mode, Settings, and Quit; chat, appearance, character, and quick actions live in Settings.
- The system-tray menu provides visibility, chat, memory, walking, and Safe Mode controls.
- `Ctrl+Super+L` opens chat and focuses the prompt; `Esc` closes the chat panel.
- Optional reduced motion, selectable mouse-input backend, and Gemini, Groq, or custom OpenAI-compatible AI provider settings.

### Desktop and system tools

- Search installed applications; launch or close apps; open websites, browser tabs, web searches, and YouTube results.
- Interact with the desktop using mouse, keyboard, shortcuts, scrolling, and drag-and-drop. Read or set clipboard text.
- Control system volume and media playback, and show desktop notifications.
- Read webpage content, create PNG or SVG drawings, and run commands in a terminal.
- Check the time, Linux and Python versions, system memory, home-disk space, battery, desktop session, and Doom's own resource usage.
- Search and open KDE System Settings pages. Change supported current-user GSettings values with confirmation.

### Files, notes, and reminders

- Find, list, and search files; read and create files; create folders; copy, move, rename, open, or send files to the trash.
- Generate DOCX, PDF, CSV, PNG, and editable SVG files.
- Keep local memories, notes, todos, reminders, and reusable workflows. Search saved notes and past chat; snooze or cancel reminders.
- Prepare email, WhatsApp, and Telegram message drafts. Doom does **not** send messages.

## Requirements

- Linux desktop session for the full desktop automation and system-integration features
- Python 3.10 or newer
- An API key for Gemini, Groq, or another OpenAI-compatible endpoint, or a local endpoint such as Ollama
- Desktop input support is optional. X11 uses XTest; Wayland uses `ydotool` when available.
- The Windows `.exe` supports the companion, chat, and local file tools; Linux-specific desktop automation and system settings tools are unavailable there.

## Setup

Clone or download the project, then create a virtual environment and install the dependencies:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

To configure an API key from the app, open Settings → AI + Input, choose Gemini, Groq, or a custom endpoint, enter the key, and save. Keys are saved in the operating system credential store (Linux Secret Service or Windows Credential Manager). You can also continue to use `.env` for `API_KEY`, `BASE_URL`, and `MODEL`.

To configure through `.env`, create a local environment file from the example:

```bash
cp .env.example .env
```

Edit `.env` and set `API_KEY` and, if needed, `BASE_URL` and `MODEL`. The example defaults to Google's OpenAI-compatible Gemini endpoint. For Groq use `https://api.groq.com/openai/v1` and a Groq-supported model. For a local OpenAI-compatible server, set `BASE_URL` to its `localhost` URL; a remote API key is not required for local endpoints.

## Run

```bash
./run.sh
```

## Downloads and Linux packages

Tagged GitHub releases publish prebuilt downloads for Windows x64 (`.exe`), Debian/Ubuntu x64 (`.deb`), and other x64 Linux distributions (AppImage), with SHA-256 checksum files:

- [Download the latest Doom release](https://github.com/devRegan/Doom/releases/latest)
- Debian/Ubuntu: download the `.deb` asset and install it with `sudo apt install ./doom-companion_*.deb`.
- Other supported x64 Linux distributions: download the AppImage, make it executable (`chmod +x Doom-*-x86_64.AppImage`), then run it.
- Arch Linux: `packaging/arch/PKGBUILD` is an AUR starting recipe. It must be updated with the actual release version and verified checksums, then published to the AUR before `paru`/`yay` can install it. After publication, the command will be `paru -S doom-companion-bin` or `yay -S doom-companion-bin`. This project does not currently publish an AUR package.
- Windows: download `Doom-windows-x64.exe`. It is not code-signed, so Windows SmartScreen may show a warning. Verify the downloaded file against the release checksum.

To publish installers, push a version tag such as `v0.1.2`; the release workflow runs the test suite, smoke-tests the Linux and Windows applications, builds the packages, and attaches the assets. Release builds should still be tested on clean target machines before broad distribution.

## Configuration and safety

- Settings saves API keys in the operating system credential store and never displays a saved key. An unlocked Linux Secret Service keyring is required for secure key storage; `.env` remains an optional fallback.
- Settings exposes Safe Mode: with it enabled, Doom asks before risky actions; disabling it automatically approves tools that are already marked as requiring confirmation. Blocked tools remain blocked.
- Doom runs as your logged-in user; it does not elevate privileges. Safe Mode is enabled by default and asks before actions that can change files, settings, or desktop state. `AUTO_APPROVE=false` keeps confirmation enabled; setting it to `true` skips Doom's confirmation dialogs but does not grant additional operating-system permissions.
- File tools are restricted to your home and project directories by default. Add other user-accessible roots as a comma-separated list in `ALLOWED_DIRS`.
- On Wayland, `ydotoold` must be running for desktop input. Start it with `--touch-on` (`-T`) to enable absolute pointer movement. The Settings dialog can select a backend explicitly.
- Doom stores preferences, chat history, memories, notes, and logs in the per-user application data directory (XDG data on Linux, AppData on Windows). Existing project-local SQLite data is copied into that directory on first run. API keys are stored separately in the operating system credential store or read from `.env`.

## Release readiness

The release workflow is a starting point, not a claim of production certification. Before wide distribution, choose and add a project license, test each package on clean supported systems, publish and maintain the AUR package, and consider Windows code signing. Current binary releases target x86_64; other CPU architectures are not built.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```
