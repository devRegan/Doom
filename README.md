# Doom

A floating Linux desktop AI companion built with PySide6 and an OpenAI-compatible tool-calling loop.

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
