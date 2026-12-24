# Ai-agent

A human-supervised Python coding agent powered by Gemini.

Ai-agent is evolving from a conversational Python assistant into a project-aware coding agent. The intended workflow is to inspect a selected codebase, understand its structure, plan changes, request approval, apply approved changes, run controlled checks, and report verifiable results.

## Current status

**Milestone:** M3 — Project workspace, approved file editing, and metadata inspection (implementation in progress).

The completed M2 foundation provides a provider-neutral conversation service, a Gemini adapter, bounded retries for transient provider failures, SQLite-backed conversation history, a Persian right-to-left PySide6 desktop interface, and an optional CLI. Sessions and completed message pairs survive application restarts. Tool calls are also recorded per session in SQLite, including the tool name, bounded arguments and output, success/error state, execution duration, and timestamp. Tool activity is restored when an earlier conversation is reopened. The database schema is migrated from version 1 to version 2 without deleting existing conversations. Tool arguments and results are stored locally; each is capped at 4,000 characters and common credential values are redacted before persistence.

The default model is `gemini-2.5-flash`. Override it locally with `GEMINI_MODEL` in `.env`. Gemini free-tier daily quota exhaustion is treated as a non-retryable error; temporary service, network, and rate-limit failures use bounded retries.

M3 connects the selected project workspace to Gemini function calling. The model can inspect bounded project metadata, list files, read UTF-8 files, and search literal text. It can also propose file creation or editing through approval-gated tools. Existing-file edits use a retained snapshot, a GUI diff preview, stale-file checks, and a byte-exact backup before replacement. The provider-neutral agent loop validates tool names and arguments, limits tool rounds and total calls, bounds returned text, checks cancellation, and persists completed turns and tool activity. Project tools are unavailable until a project is selected. Shell and code execution remain disabled.

## Interface

- Persian right-to-left layout.
- Sidebar with previous conversations and a new-chat action.
- Chat transcript with distinct user and assistant messages.
- Multiline message editor; Ctrl+Enter sends, Enter inserts a new line.
- Model indicator and request status.
- Live tool activity panel, with persisted tool history restored when a conversation is reopened.
- Model calls run in a background thread so the window remains responsive.
- Conversation history is stored locally in `~/.pyagent/sessions.sqlite3` (inside the user home directory on Windows).

## Core principles

- Human approval for every state-changing or host-affecting action.
- Project inspection tools are bounded and available only for the selected workspace.
- Every file creation or modification requires a fresh approval for the exact operation.
- Tool names, argument types, result sizes, tool rounds, and total calls are bounded.
- File creation and editing are implemented with approval, diff preview, and automatic backups; deletion, shell, and code execution are not implemented.
- Project-root confinement for file operations.
- No unrestricted shell access.
- Sandboxed execution is a prerequisite for autonomous test-and-fix workflows.
- Persistent, inspectable session history and project memory.
- Deterministic tests that do not require live Gemini access.

## Development

Python 3.12 is required. Install the project and development dependencies:

```powershell
python -m pip install -e ".[dev]"
ruff check .
pytest
```

Set `GEMINI_API_KEY` in a local `.env` file before launching the application. The model setting is optional:

```dotenv
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-2.5-flash
```

Launch the desktop application:

```powershell
python main.py
```

Launch the terminal interface if needed:

```powershell
python main.py --cli
```

Never commit API keys, environment files, local databases, virtual environments, or project secrets.

## Architecture and security

- [Architecture specification](docs/ARCHITECTURE.md)
- [Forge adaptation decisions](docs/ADAPTATION_NOTES.md)
- [Security baseline](docs/SECURITY.md)

Forge is an architectural reference only. PyAgent implements its own components; no Forge source code is copied into this repository.
