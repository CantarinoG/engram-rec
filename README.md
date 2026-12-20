# engram-rec

Local-first memory for AI agents. See [PLAN.md](PLAN.md) for the design.

## Setup (Linux, sway)

```bash
sudo apt install grim tesseract-ocr tesseract-ocr-por tesseract-ocr-eng swayidle
uv sync
uv run engram-rec init
uv run engram-rec run -v        # capture daemon
uv run engram-rec search "something you saw" --since 2h
```

Pause capture with `engram-rec toggle` (bind it to a sway hotkey).

## Claude Code (MCP)

```bash
claude mcp add engram -- uv --directory /path/to/engram-rec run engram-rec mcp
```

Read-only tools: `search_memory`, `timeline`, `recent_context`, `status`.
The server only reads the database, so it works whether or not the daemon is running.
