<div align="center">
  <img src="assets/doom.svg" width="112" alt="Doom companion">
  <h1>Doom</h1>
  <p><strong>A floating AI desktop companion for Linux and Windows.</strong></p>
  <p>
    Chat with an animated companion, connect your preferred AI provider, and use optional desktop tools with safety controls.
  </p>
  <p>
    <a href="https://github.com/devRegan/Doom/releases/latest">Download the latest release</a>
    &nbsp;·&nbsp;
    <a href="https://github.com/devRegan/Doom/issues">Report a problem</a>
  </p>
  <p>
    <a href="https://github.com/devRegan/Doom/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/devRegan/Doom/actions/workflows/tests.yml/badge.svg"></a>
    <a href="https://github.com/devRegan/Doom/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/devRegan/Doom"></a>
    <img alt="Platforms: Linux and Windows" src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows-5965e0">
  </p>
</div>

---

## About

Doom is a desktop companion built with Python and PySide6. It stays on top of your windows and combines a conversational interface with optional tools for working with files, applications, and your desktop.

Choose Gemini, Groq, a custom OpenAI-compatible service, or a local model endpoint. Doom runs as your user account; it does not elevate privileges.

## Features

- **Companion and chat** — animated characters, streamed replies, conversation history, and a stop control for active responses.
- **Your choice of model** — configure Gemini, Groq, a custom OpenAI-compatible API, or a local endpoint.
- **Desktop assistance** — search and launch applications, open websites, control supported desktop input, and inspect the screen when requested.
- **Files and productivity** — search and manage files, create documents and drawings, and keep local notes, memories, reminders, and workflows.
- **Safety controls** — Safe Mode asks before actions that require confirmation. File access is limited to approved locations.
- **Personalization** — choose a character, adjust motion and input preferences, and switch chat themes.

### Companion characters

The default companion is Doom Robot. Other characters have their own appearance, greeting, and conversational style.

<table>
  <tr>
    <td align="center"><img src="assets/characters/ai_companion_character/screen.png" width="125" alt="Kori the Fox"><br>Kori the Fox</td>
    <td align="center"><img src="assets/characters/jellyfish_companion/screen.png" width="125" alt="Jellyfish"><br>Jellyfish</td>
    <td align="center"><img src="assets/characters/moss_frog_companion/screen.png" width="125" alt="Moss Frog"><br>Moss Frog</td>
    <td align="center"><img src="assets/characters/octopus_companion/screen.png" width="125" alt="Octopus"><br>Octopus</td>
    <td align="center"><img src="assets/characters/owl_scholar_companion/screen.png" width="125" alt="Owl Scholar"><br>Owl Scholar</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/characters/pufferfish_companion/screen.png" width="125" alt="Pufferfish"><br>Pufferfish</td>
    <td align="center"><img src="assets/characters/red_panda_companion/screen.png" width="125" alt="Red Panda"><br>Red Panda</td>
    <td align="center"><img src="assets/characters/seahorse_companion/screen.png" width="125" alt="Seahorse"><br>Seahorse</td>
    <td align="center"><img src="assets/characters/shiba_companion/screen.png" width="125" alt="Shiba"><br>Shiba</td>
    <td align="center"><img src="assets/characters/squirrel_companion/screen.png" width="125" alt="Squirrel"><br>Squirrel</td>
  </tr>
</table>

## Download and install

**Current release: [v0.1.4](https://github.com/devRegan/Doom/releases/tag/v0.1.4).** Release downloads are x86-64 builds. See the [latest release page](https://github.com/devRegan/Doom/releases/latest) for files and SHA-256 checksums.

### Windows

1. Download `Doom-windows-x64.exe` from the [latest release](https://github.com/devRegan/Doom/releases/latest).
2. Run the executable and configure an AI provider in Settings.

The executable is not code-signed, so Windows SmartScreen may display a warning. Verify the download using `SHA256SUMS-windows.txt`. Windows supports the companion, chat, and local file tools; Linux-specific desktop automation and system settings are unavailable.

### Debian or Ubuntu

Download the `.deb` from the release page, then install it from the directory where it was saved:

```bash
sudo apt install ./doom-companion_*_amd64.deb
```

### Other Linux distributions

Download the x86-64 AppImage, make it executable, and run it:

```bash
chmod +x Doom-*-x86_64.AppImage
./Doom-*-x86_64.AppImage
```

AppImage startup may require FUSE support from your distribution.

### Arch Linux

**There is not currently a published AUR package.** The repository contains a starter PKGBUILD, but it is not ready for installation through `paru` or `yay` until it has verified checksums and is published to the AUR.

## Configure an AI provider

The simplest option is to configure a key in the app:

1. Open **Settings → AI + Input**.
2. Select Gemini, Groq, or a custom endpoint.
3. Enter the API key and save.

Saved keys use the operating system credential store (Linux Secret Service or Windows Credential Manager). On Linux, an unlocked Secret Service keyring is required.

### Optional `.env` configuration

For development or manual configuration, copy the example file and edit it:

```bash
cp .env.example .env
```

Set `API_KEY`, and optionally `BASE_URL` and `MODEL`. The example is configured for Gemini. For Groq, use its OpenAI-compatible base URL, `https://api.groq.com/openai/v1`, and a model supported by your account. For a local OpenAI-compatible service, set `BASE_URL` to its local endpoint. Do not commit `.env` or share API keys.

## Run from source

Linux development requires Python 3.10 or newer:

```bash
git clone https://github.com/devRegan/Doom.git
cd Doom
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

## Safety and privacy

- Doom runs with your normal user permissions and cannot bypass operating-system access controls.
- Safe Mode is enabled by default. You can change it in Settings; disabling it may automatically approve tools marked as requiring confirmation. Blocked tools remain blocked.
- File tools are limited to your home and project directories by default. `ALLOWED_DIRS` can add other user-accessible locations.
- If you ask Doom to inspect your screen, the captured image may be sent to the AI provider you configured.
- Preferences, chat history, notes, memories, and logs are stored locally in the per-user application data directory. API keys are stored separately in the OS credential store or read from `.env`.

Review proposed actions and the permissions you grant before using desktop or file tools.

## Development and tests

Run the test suite from the repository root:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

GitHub Actions runs the tests and builds and smoke-tests the Linux and Windows executables for tagged releases. This does not replace installation testing on every target distribution or Windows system.

## Project status

Doom is an actively developed project. Releases are x86-64 and Windows downloads are unsigned. The project does not currently include a license file; until one is added, do not assume permission to redistribute or modify it.
