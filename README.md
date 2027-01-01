# Doom

A floating Linux desktop AI companion built with PySide6 and an OpenAI-compatible tool-calling loop.

## Features

- Animated companion with idle, curious, thinking, excited, walking, and sleep states.
- Choose Doom's default robot or one of 10 illustrated companions; custom companions use native Qt SVG rendering with character-specific body-part animations and expressions, plus their own greeting and AI response style. Their standalone artwork lives in `assets/characters/`.
- Right-click the companion for screen summaries, suggestions, memory, settings, and controls.
- `Ctrl+Super+L` opens chat and focuses the prompt; `Esc` closes the chat panel.
- Tray controls for safe mode, autonomous walking, memory, and visibility.
- Search and launch installed graphical applications and jump directly to KDE System Settings modules.
- Search authorized file trees, create/copy/move/trash files, open files in their default apps, and create DOCX, PDF, CSV, PNG, and editable SVG files.
- Prepare email, WhatsApp, and Telegram drafts; Doom never sends a message.
- Local notes and bounded prompt memory, one-time/repeating reminders, snoozing, and reminder notifications.
- Saved task workflows that run only when explicitly requested and retain per-action confirmations.
- System memory, home-disk, battery, and desktop-session status, plus process-memory and local database/log-size diagnostics.
- Streaming chat uses incremental updates; temporary screenshots are removed after being attached to a request.
- Optional reduced-motion and AI endpoint/input-backend preferences in the Settings dialog (right-click or tray).

## Permissions

Doom runs as the logged-in desktop user; it does not gain root privileges. In Safe Mode, file tools can access the home and project directories, and ask before listing, searching, reading, writing, or moving files. The operating system still decides which paths that user can access. Add extra user-accessible roots with the comma-separated `ALLOWED_DIRS` setting.

`AUTO_APPROVE=false` is the default. Setting it to `true` skips Doom's confirmation dialogs, but does not grant root or override operating-system permissions. Desktop input requires an available XTest display or a working `ydotoold`; `get_permission_status` reports the selected backend and prerequisites.

Mouse input uses XTest in X11 sessions and ydotool in Wayland sessions by default. In Wayland, start `ydotoold` with `--touch-on` (`-T`) to provide absolute pointer coordinates; without it, Doom reports that it is using relative movement, which can be affected by pointer acceleration. Restarting the user's ydotoold service may be necessary after changing its launch options. The Settings dialog can select a backend explicitly, but XTest on Wayland may only reach XWayland applications. System-setting edits are limited to current-user GSettings values and require confirmation; KDE settings pages are opened by verified module ID.

`find_files` searches within the requested path, which must be under the home/project roots or an `ALLOWED_DIRS` entry. It prunes generated/cache directories and stops after eight seconds. Model context includes at most 100 recent memories and 8 short note summaries, capped at roughly 5,000 characters; full memories and notes remain in the local SQLite database. Chat history is stored on disk and only a small recent window is loaded at startup.

The Settings dialog stores the model and API URL in Doom's local preferences; the API key remains in `.env` and is never shown by the dialog. A local OpenAI-compatible endpoint (for example, Ollama) can be used without a remote API key by selecting a `localhost` URL.

## Setup

1. Copy `.env.example` to `.env` and set your `API_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Install dependencies into `.venv`:
   ```bash
   python -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

## Run

```bash
./run.sh
```

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```
