# engram-rec — plan

A local-first memory for AI agents. Clients record what you see, say and work on;
a hub on a Linux PC indexes it and exposes it to Claude Code over MCP.
Nothing leaves the machine unless you query it through a cloud model.

## Scope

- **MVP: Linux only** (sway/Wayland). The hub and the Linux client run on the same PC.
- **Later:** Android client, then Windows client, both syncing to the Linux hub.
- The MCP server exists only while the hub is running. Remote clients (later) keep
  recording into a local outbox and sync when the hub is reachable.

## Architecture

```
capture worker(s) -> queue -> OCR worker -> SQLite (FTS5) + frame store
                                                  ^
                              MCP server (stdio, read-only) -> Claude Code
```

Capture never waits on OCR or indexing. It drops frames into a queue; slow
processing delays indexing, never recording.

For later clients: dumb clients (capture, dedupe, durable outbox) and a smart hub
(OCR, transcription, indexing). Transport over Tailscale/WireGuard with TLS and
per-device tokens. Uploads are idempotent (device id + content hash) and resumable.

## Capture rules (Linux MVP)

A daemon (systemd user service) starts at login. On each tick it evaluates:

**Hard gates — if any is true, capture nothing**
- Paused (`engram-rec pause`, or hotkey).
- Screen locked or machine suspending.
- Idle: no keyboard/mouse input for 60 s.
- Focused window matches the exclusion list (app id, title and URL patterns).
  The list ships empty and is user-edited.

**Triggers — when the gates are open, capture on**
- Focused window change (sway IPC event).
- Window title change (e.g. new browser tab).
- Timer, every 5-10 s while staying in one window.

**What is captured**
- The focused window only, not the whole screen (whole-screen is a setting).

**Filters before storing**
1. Visual dedup: skip frames whose perceptual hash is essentially unchanged.
2. Text dedup: skip if OCR text is nearly identical to the previous capture of
   the same window.

No redaction: text is stored as OCR'd.

## Storage and retention

- Text (OCR output, window/app metadata, timestamps) is kept long-term in SQLite
  with FTS5 full-text search.
- Frames are temporary: downscaled WebP, deleted after `frame_retention`
  (default 3 days; `0` = text-only, delete right after OCR).
- Retention is a policy, not a manual cleanup. The blob store path is configurable
  so it can live on another drive.

## MCP tools (read-only)

`search(query, source, time_range)`, `timeline(start, end)`,
`recent_context(minutes)`, `status`.

## Decisions

| Topic | Decision |
|---|---|
| Language | Python for hub and Linux/Windows clients; Kotlin for Android |
| Network (later clients) | Tailscale/WireGuard |
| Audio | Opt-in, later; not in MVP |
| Files | Watcher with ignore rules, after the MVP |
| Redaction | None |
| Exclusion list | Starts empty |
| Capture scope | Focused window, 60 s idle, 5-10 s timer |
| Disk | Retention policy; blob store on a separate drive if needed |

## Phases

0. **Foundation** — repo layout, config, SQLite schema, `status` command.
1. **Linux screen capture** — gates, triggers, dedup, OCR, search.
2. **MCP server** — connect to Claude Code, test with real questions.
3. **Retention and hardening** — frame/text retention, systemd user service, pause control, tests.
4. **Linux audio** (opt-in) — VAD plus local Whisper on the GPU.
5. **Files** — inotify watcher with ignore rules.
6. **Android client** — Kotlin app: accessibility text, optional screenshots, outbox sync.
7. **Windows client** — capture, UI Automation text, outbox sync.

## Android notes (verify before phase 6)

MediaProjection asks for consent per session on recent Android; `FLAG_SECURE` apps
render blank; background mic needs a visible foreground service; system and call
audio capture is mostly blocked. The phone will be the weakest source.
