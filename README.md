# Ai-agent

A human-supervised Python coding agent powered by Gemini.

Ai-agent is evolving from a conversational Python assistant into a project-aware coding agent. The intended workflow is to inspect a selected codebase, understand its structure, plan changes, request approval, apply approved changes, run controlled checks, and report verifiable results.

## Current status

**Milestone:** M1 — Reliable conversational core (in development).

The current branch introduces a provider-neutral conversation service, a Gemini adapter, bounded retries for transient provider failures, and a thin interactive CLI. Conversation history is currently held in memory and is lost when the process exits. Persistent sessions are planned for M2.

The default model is `gemini-2.5-flash`. Override it locally with `GEMINI_MODEL` in `.env`. Gemini free-tier daily quota exhaustion is treated as a non-retryable error; temporary service, network, and rate-limit failures use bounded retries.

No project-inspection tools, file-writing tools, shell execution, or autonomous tool calls are enabled.

## Core principles

- Human approval for every state-changing or host-affecting action.
- Read-only project inspection is separated from write and execution capabilities.
- Project-root confinement for file operations.
- No unrestricted shell access.
- Sandboxed execution is a prerequisite for autonomous test-and-fix workflows.
- Persistent, inspectable session history and project memory.
- Deterministic tests that do not require live Gemini access.

## Planned capabilities

1. Understand a Python project and its structure.
2. Maintain session history and project-specific context.
3. Produce an implementation plan before changing files.
4. Request approval before writes, installs, or command execution.
5. Apply bounded changes and run approved tests in an isolated environment.
6. Report changed files, test results, and remaining risks.

## Development

Python 3.12 is required. Install the project and development dependencies:

```powershell
python -m pip install -e ".[dev]"
ruff check .
pytest
```

Set `GEMINI_API_KEY` in a local `.env` file before launching the CLI. The model setting is optional:

```dotenv
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-2.5-flash
```

Run the application:

```powershell
python main.py
```

Never commit API keys, environment files, local databases, virtual environments, or project secrets.

## Architecture and security

- [Architecture specification](docs/ARCHITECTURE.md)
- [Forge adaptation decisions](docs/ADAPTATION_NOTES.md)
- [Security baseline](docs/SECURITY.md)

Forge is an architectural reference only. PyAgent implements its own components; no Forge source code is copied into this repository.
