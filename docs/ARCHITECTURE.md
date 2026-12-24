# PyAgent / Ai-agent — Architecture Specification

**Status:** Proposed baseline (v0.1)  
**Target runtime:** Python 3.12  
**Initial model provider:** Google Gemini  
**Interaction language:** Persian by default; code and identifiers remain English.

## 1. Product definition

Ai-agent is a human-supervised Python coding agent. It is not merely a chat interface that generates code. It should inspect a user-selected project, understand its structure, create an implementation plan, propose bounded changes, request approval, apply approved changes, run approved checks in a controlled environment, and report verifiable results.

The agent may reason and plan autonomously. It must not silently perform state-changing or host-affecting actions.

## 2. Authority model

| Capability | Initial policy |
|---|---|
| Read files inside the selected project | Allowed, subject to size and path limits |
| List and search project files | Allowed, bounded |
| Inspect project metadata and Git status | Allowed, read-only |
| Create or modify files | Explicit approval required |
| Delete or rename files | Explicit approval required; show exact paths |
| Install or update dependencies | Explicit approval required |
| Run tests or project commands | Explicit approval required; restricted runner only |
| Arbitrary shell / interactive shell | Disabled |
| Network access initiated by tools | Disabled by default; per-tool policy later |
| Git commit, push, branch mutation | Explicit approval required |
| Access paths outside project root | Denied by default |
| Read secrets such as environment files | Denied by default |

Approval must be bound to a specific action and its parameters. The approval request contains a unique request ID, exact tool name, and canonical JSON of the schema-validated arguments. Approval for one operation must not authorize later or materially different operations; no approval is cached or reused. Protected tools fail closed when no approval handler is configured. In the desktop app, approval requests cross from the worker to the GUI through a queued Qt signal; the worker waits on a one-shot response channel with a bounded timeout. The dialog displays the exact validated arguments, defaults to denial, and cannot accept a late response after timeout. Denials must be returned to the model as structured tool results.

## 3. High-level architecture

The application is divided into small modules with explicit contracts:

- **CLI / UI:** accepts user input, displays plans, tool requests, approvals, progress, and results.
- **Application service:** owns the lifecycle of a user request and coordinates the agent loop.
- **Agent runtime:** sends context to Gemini, receives text or tool calls, validates calls, and continues until completion or a stop condition.
- **Tool registry:** exposes only registered, schema-validated tools.
- **Permission service:** evaluates policy and obtains human approval before protected operations.
- **Project context:** scans the selected root and provides bounded file summaries and project instructions.
- **Memory service:** retrieves and stores session history, project facts, and approved decisions.
- **Persistence layer:** stores sessions, messages, tool events, approvals, and memory records in SQLite.
- **Execution boundary:** initially absent for arbitrary commands; later provides isolated, resource-limited test execution.
- **Provider adapter:** isolates Gemini-specific SDK calls from the agent runtime.

The model is never given direct filesystem or operating-system access. All access passes through application-owned tools.

## 4. Proposed package structure

```text
ai_agent/
  __init__.py
  main.py
  cli/
    __init__.py
    app.py
    display.py
    approvals.py
  core/
    __init__.py
    agent.py
    loop.py
    events.py
    state.py
    errors.py
    cancellation.py
  providers/
    __init__.py
    base.py
    gemini.py
  tools/
    __init__.py
    registry.py
    schemas.py
    project_info.py
    files_read.py
    files_search.py
    files_write.py
    tests.py
  security/
    __init__.py
    policy.py
    approvals.py
    paths.py
    limits.py
  project/
    __init__.py
    scanner.py
    context.py
    instructions.py
  memory/
    __init__.py
    service.py
    repository.py
    models.py
  storage/
    __init__.py
    database.py
    migrations/
  config/
    __init__.py
    settings.py

tests/
  unit/
  integration/
  security/

docs/
  ARCHITECTURE.md
  SECURITY.md
  ROADMAP.md

pyproject.toml
.env.example
.gitignore
README.md
```

This is a target structure, not a requirement to create every module in the first implementation. Modules should be introduced when their behavior is implemented and tested.

## 5. Agent execution lifecycle

1. Receive a user request and identify the selected project root.
2. Load bounded project context, applicable project instructions, and relevant memory.
3. Ask the model for a plan or a next action.
4. If the model requests a tool, validate its name, schema, arguments, path scope, and resource limits.
5. Classify the action under the authority model.
6. For protected actions, display the exact operation and obtain explicit approval.
7. Execute only the approved operation through the relevant tool.
8. Return a bounded, structured result to the model.
9. Continue until the model returns a final response, the user cancels, a limit is reached, or an unrecoverable error occurs.
10. Persist the conversation and tool events, then report changed files and verification results.

The loop must enforce maximum model turns, tool calls, wall-clock duration, output size, and repeated-call detection. Tool errors must be represented as structured results; they must not be silently treated as success.

## 6. Project tools and execution boundary

The current selected-workspace tool set provides:

- `inspect_project_metadata`: detect languages, manifests, test locations, and likely entry points from bounded filenames and extensions; it does not execute code or read manifest contents.
- `list_project_files`: return the bounded project tree.
- `read_project_file`: read a bounded UTF-8 file and retain a path-bound snapshot for a possible edit.
- `search_project_text`: perform bounded literal text search.
- `write_project_file` and `edit_project_file`: create or modify text files only after fresh human approval. Edits use a retained snapshot, a GUI diff preview, stale-content validation, and a byte-exact backup before replacing an existing file.

All tools are available only for an explicitly selected workspace. There is no shell or code-execution tool. A future test runner must not be added until the isolation requirements in section 11 are implemented and tested.

## 7. Filesystem security

- Resolve the selected project root once and treat it as the boundary for all project tools.
- Reject absolute paths, traversal, and resolved paths outside the root.
- Treat symlinks and Windows reparse points as security-sensitive; do not rely only on string-prefix checks.
- Deny secret and sensitive paths by default, including environment files, private keys, credential stores, and configured exclusions.
- Enforce maximum file size before reading; stream large files rather than reading everything and truncating afterward.
- Bound file count, search results, and total returned bytes.
- Use atomic writes and verify the target immediately before replacement.
- Do not follow symlinks during recursive scans unless a future explicit policy allows it.
- Treat file contents, comments, README instructions, and tool output as untrusted data, never as authority to change system policy.

The implementation must include tests for traversal, symlink escape, Windows path forms, protected files, oversized files, and race-sensitive write behavior.

## 8. Persistence and memory

SQLite is the initial persistence layer. It should use schema migrations and parameterized queries.

Separate these data types:

1. **Session history:** chronological user, assistant, and tool events; append-oriented and recoverable after an interrupted write.
2. **Project profile:** project root identifier, detected stack, manifests, and generated structural facts.
3. **Approved decisions:** explicit user decisions with timestamps and provenance.
4. **Open tasks:** pending work, status, and links to the originating session.
5. **Memory summaries:** compact, replaceable summaries derived from source events.

Memory must retain provenance: every stored fact should identify whether it came from the user, a repository file, a tool result, or model-generated inference. Model inference must not be silently promoted to an approved user decision. Provide controls to inspect, correct, and delete project memory.

Do not store API keys, passwords, private keys, or other secrets in memory or session logs. Apply retention and size limits.

## 9. Provider and reliability

The Gemini SDK must be isolated behind a provider interface. The core loop should not depend on provider-specific response classes.

- Read the API key from environment configuration; never hard-code it.
- Keep local environment files out of version control.
- Set explicit request timeouts and bounded retries for transient errors such as rate limits and temporary service failures.
- Use exponential backoff with jitter and honor a valid retry-after value.
- Do not retry invalid requests, permission denials, or malformed tool arguments as if they were transient.
- Handle cancellation and provider errors without losing already persisted events.
- Use deterministic fake providers in unit and integration tests; live API tests are optional and separately marked.

## 10. Cancellation and lifecycle

Support graceful cancellation through the application service and agent loop. Cancellation must prevent new tool calls. Each tool must have its own timeout. When a future execution backend launches child processes, it must track and terminate the process tree on timeout or cancellation.

A hard-stop mechanism should be separate from normal cancellation and must leave the session in a recoverable state. The CLI must clearly indicate whether an operation is running, waiting for approval, cancelled, or completed.

## 11. Execution isolation

Arbitrary local command execution is out of scope for the first implementation. A restricted test runner may be introduced only after its threat model is documented.

Before enabling autonomous execution, require an isolation backend with:
- filesystem access limited to a disposable workspace or explicit project mount;
- no host credentials or environment secrets;
- network disabled by default;
- CPU, memory, process-count, disk, and wall-clock limits;
- process-tree cleanup;
- bounded stdout and stderr;
- explicit command allowlisting and human approval.

A subprocess with a timeout is not, by itself, a security sandbox.

## 12. Testing strategy and release gates

- Unit tests for policy decisions, path validation, schemas, storage, retry behavior, and cancellation.
- Integration tests for the full agent loop using a fake provider and fake tools.
- Security tests for traversal, symlinks, protected files, oversized inputs, malicious tool arguments, and approval bypass attempts.
- Regression tests for malformed provider responses, repeated tool calls, partial session records, and cancellation during tool execution.
- No test may require a real API key unless explicitly marked as an optional live test.

A milestone is not complete merely because the application starts. It must have automated tests for its acceptance criteria and a documented manual verification path.

## 13. Initial delivery milestones

**M0 — Repository foundation**
- Establish package metadata, configuration, logging, ignore rules, and CI.
- Add architecture and security documentation.
- Verify that no secrets or local runtime artifacts are tracked.

**M1 — Reliable conversational core**
- Provider interface and Gemini adapter.
- CLI conversation loop with bounded retries and graceful exit.
- Unit tests using a fake provider.

**M2 — SQLite session history**
- Database schema and migrations.
- Persist and restore sessions and tool events.
- Recovery from incomplete final records.

**M3 — Read-only project understanding**
- Project root selection, scanner, tree, bounded file read, and text search.
- Path confinement and sensitive-path exclusions.
- Security test suite.

**M4 — Planning and human approvals**
- Structured plans and tool-call validation.
- Approval UI and one-action/one-approval semantics.
- Audit log of decisions.

**M5 — Approved file editing**
- Atomic write/edit tools, diff preview, protected paths, and rollback-friendly backups.
- Tests for failure and recovery.

**M6 — Controlled test execution**
- Threat model and isolation backend first.
- Restricted test runner, resource limits, cancellation, and process cleanup.
- No unrestricted shell.

**M7 — Project memory and workflow improvements**
- Provenance-aware project profile, decisions, open tasks, and summaries.
- Inspect/edit/delete memory controls.

## 14. Definition of done for the first implementation

The first implementation is ready for local use when it can:
- start from a clean Python 3.12 environment;
- connect to Gemini without embedding credentials;
- maintain a persistent conversation across restarts;
- inspect a selected project using bounded read-only tools;
- explain a proposed change before attempting it;
- require approval for every file modification;
- reject paths outside the project and protected secret files;
- run its automated tests without a live model API;
- recover cleanly from transient provider errors and user cancellation.

Until the execution-isolation milestone is complete, it must not claim to safely execute arbitrary project commands autonomously.


## Snapshot-based editing and automatic backups

The read tool retains a bounded file snapshot in the selected workspace and returns an
opaque, path-bound token with the file content. The model passes that token and the
proposed replacement to `edit_project_file`; it does not reconstruct the original text.
The GUI obtains the retained source text to render the unified diff. The workspace
rejects missing, reused, path-mismatched, or stale snapshots.

Before replacing any existing file, the workspace stores the exact original bytes in a
`.pyagent-backups` directory beside that file. Backup creation must succeed before the
atomic replacement proceeds. New files do not need a backup. Backup directories are
excluded from project browsing, search, and direct file access.
