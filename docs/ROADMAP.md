# Development Roadmap

## M2 — Persistent sessions and desktop interface

Status: complete and manually verified.

- [x] SQLite-backed conversations survive application restarts.
- [x] Persian PySide6 desktop interface launches.
- [x] Multiple conversations remain isolated and selectable.
- [x] Tool activity is persisted and restored with a session.
- [x] Automated tests and Ruff checks pass.
- [x] Manual Gemini/UI smoke test completed.

## M3 — Project understanding and approved file editing

Status: core implementation in place; editing and backup workflow manually verified. New metadata inspection awaits local verification.

- [x] Select a project root and confine file operations to it.
- [x] Provide a deterministic, bounded project tree.
- [x] Read bounded UTF-8 files and search literal text.
- [x] Implement static detection of languages, manifests, test paths, and likely entry points without executing code.
- [ ] Run the updated local regression suite and manually verify the metadata tool.
- [x] Exclude generated directories and sensitive paths; reject traversal and links.
- [x] Expose project tools through schema validation and bounded tool-call execution.
- [x] Require exact, one-time human approval for file creation and edits.
- [x] Preview edits as a unified diff based on a retained, path-bound snapshot.
- [x] Reject stale or reused snapshots.
- [x] Create a byte-exact backup before replacing an existing file; fail closed if backup creation fails.
- [x] Persist tool activity and restore it when reopening a session.
- [x] Verify the GUI edit approval and backup workflow manually.

## M4 — Controlled test execution

Status: planned; no command execution tool is enabled.

- [ ] Document and review the execution threat model.
- [ ] Select an isolation backend that does not expose host credentials or unrestricted project paths.
- [ ] Enforce network, CPU, memory, process, disk, output, and wall-clock limits.
- [ ] Add an explicit test-command allowlist and approval for each run.
- [ ] Implement cancellation and process-tree cleanup.
- [ ] Add security and integration tests before exposing the runner to Gemini.

A subprocess with a timeout is not a security sandbox. No autonomous test execution or arbitrary shell access will be enabled before the isolation requirements are met.

## M5 — Project memory and workflow improvements

Status: planned.

- [ ] Store project facts with source and timestamp provenance.
- [ ] Distinguish user-approved decisions from model-generated inferences.
- [ ] Track open tasks and completed work across sessions.
- [ ] Add controls to inspect, correct, and delete project memory.
