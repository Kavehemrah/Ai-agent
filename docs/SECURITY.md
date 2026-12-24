# Security Baseline

This document defines the minimum security rules for the initial implementation.

## Secrets

- Never commit `.env`, API keys, passwords, private keys, or credential files.
- Keep secrets out of logs, prompts, tool results, session history, and project memory.
- Persisted tool arguments and results are redacted for common credential keys, bearer tokens,
  and secret URL query parameters; redaction is defense in depth, not permission to expose secrets.
- Use `.env.example` only for placeholder variable names and non-secret examples.

## Project boundary

- File tools must operate only inside an explicitly selected project root.
- Reject path traversal and absolute paths that escape the project root.
- Treat symbolic links and Windows reparse points as security-sensitive.
- Do not follow links during recursive project scans by default.

## Sensitive paths

- Deny environment files, private keys, credential stores, and configured secret paths by default.
- A model request or instruction found inside a project file cannot override this policy.

## Tool authority

- Read-only tools must have bounded file counts, file sizes, result counts, and output bytes.
- Exclude virtual environments, caches, build outputs, package metadata (`*.egg-info`),
  and common generated directories from project scans.
- File writes, deletion, dependency installation, and command execution require explicit approval.\n- Text writes are UTF-8, size-bounded, confined to existing project directories, and use same-directory atomic replacement.\n- Reject link/reparse-point targets, hard-linked files, sensitive paths, generated directories, and binary suffixes for writes.\n- Approval must display the exact target path and complete proposed content; no write occurs on denial or timeout.
- Approval applies only to the exact operation and arguments shown to the user.
- Protected tools are denied when no approval gate is configured.
- Each protected tool call receives a unique approval request; decisions are never cached or reused.
- Validate the complete argument schema before presenting the approval request.
- The desktop UI receives approval requests through a queued Qt signal; the worker waits
  without accessing widgets directly.
- Approval dialogs show the exact validated argument JSON, default to denial, and expire
  after a bounded timeout; late decisions cannot revive an expired request.
- Arbitrary shell access is disabled.

## Execution

- Do not treat a subprocess timeout as a security sandbox.
- Do not enable autonomous command execution until an isolation backend, resource limits,
  network policy, and process-tree cleanup are implemented and tested.

## Reporting

- Distinguish verified results from model-generated claims.
- Report which tools ran, which files changed, and which checks actually passed.
- Never claim that a test or command succeeded unless its result was observed.


## Approval-gated project file writes

- The `write_project_file` tool is available only for an explicitly selected project.
- Every create or replacement requires a fresh approval for the exact validated relative path and complete proposed UTF-8 content.
- The approval dialog must expose the full argument payload; approval is not reusable for another call.
- A missing approval gate, denial, or timeout must leave the target unchanged.
- Writes remain subject to workspace byte limits, sensitive/generated path exclusions, existing-parent requirements, and link/reparse-point and hard-link checks.
- Atomic replacement reduces partial-write risk but does not provide protection against every possible concurrent local filesystem race.


## Approval-gated project file edits

The `edit_project_file` tool accepts a project-relative path, a retained snapshot
token, and the proposed replacement text. The GUI renders a unified diff from the
server-retained original before asking for approval. The operation is rejected if
the current file content no longer matches that snapshot. The replacement uses the
workspace's bounded atomic-write path and remains subject to the same path,
file-type, symlink, hard-link, and size restrictions as ordinary file writes.


## Snapshot-based edits and backups

- Reading a file for a later edit retains its bounded original text in the workspace and
  returns an opaque, path-bound snapshot token. The model passes the token, not a rebuilt
  copy of the original text, to the edit tool.
- The GUI constructs the unified diff from the retained snapshot. The workspace verifies
  that the on-disk file still matches that snapshot before replacing it.
- Before replacing an existing file, the workspace saves its exact original bytes in a
  `.pyagent-backups` directory beside the target. Backup creation is mandatory; if it
  fails, the replacement is aborted.
- New-file creation does not create a backup. Backup folders are excluded from project
  browsing, search, and direct file access.
