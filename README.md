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
- Optional reduced motion, selectable mouse-input backend, and adjustable AI model and API URL in Settings.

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

- Linux desktop session
- Python 3.10 or newer
- An API key for an OpenAI-compatible endpoint, or a local endpoint such as Ollama
- Desktop input support is optional. X11 uses XTest; Wayland uses `ydotool` when available.

## Setup

Clone or download the project, then create a virtual environment and install the dependencies:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Create a local environment file from the example:

```bash
cp .env.example .env
```

Edit `.env` and set `API_KEY` and, if needed, `BASE_URL` and `MODEL`. The example defaults to Google's OpenAI-compatible Gemini endpoint. For a local OpenAI-compatible server, set `BASE_URL` to its `localhost` URL; a remote API key is not required for local endpoints.

## Run

```bash
./run.sh
```

## Configuration and safety

- The Settings dialog lets you change the model, API URL, input backend, and reduced-motion preference. API keys stay in `.env` and are never displayed in Settings.
- Doom runs as your logged-in user; it does not elevate privileges. Safe Mode is enabled by default and asks before actions that can change files, settings, or desktop state. `AUTO_APPROVE=false` keeps confirmation enabled; setting it to `true` skips Doom's confirmation dialogs but does not grant additional operating-system permissions.
- File tools are restricted to your home and project directories by default. Add other user-accessible roots as a comma-separated list in `ALLOWED_DIRS`.
- On Wayland, `ydotoold` must be running for desktop input. Start it with `--touch-on` (`-T`) to enable absolute pointer movement. The Settings dialog can select a backend explicitly.
- Doom stores preferences, chat history, memories, and notes locally in SQLite. The API key is read from `.env`.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```
