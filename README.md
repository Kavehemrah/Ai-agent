# Ai-agent

A human-supervised Python coding agent powered by Gemini.

Ai-agent is intended to evolve from a conversational Python assistant into a project-aware coding agent that can inspect a codebase, plan changes, use controlled tools, run tests, and explain its results. Actions that modify files or affect the host system require explicit human approval.

## Current status

**Phase:** Architecture and security design  
**Implementation:** Initial design only; no coding tools are enabled yet.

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

## Repository layout

The target package layout and development milestones are documented in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Development

The initial implementation will target Python 3.12. Dependencies, configuration, and test commands will be documented when the first implementation milestone is ready.

## Security

Never commit API keys, environment files, local databases, virtual environments, or project secrets. The agent must treat repository content and tool output as untrusted input. See the architecture document for the initial security requirements.
