# Development Roadmap

## M2 — Persistent sessions and desktop interface

Status: complete and manually verified.

- [x] SQLite-backed conversations survive application restarts.
- [x] Persian PySide6 desktop interface launches.
- [x] Multiple conversations remain isolated and selectable.
- [x] Automated tests and Ruff checks pass.
- [x] Manual Gemini/UI smoke test completed by the user.

## M3 — Read-only project workspace

Status: implementation in progress.

- [x] Establish a selected project-root boundary in the inspection service.
- [x] Add a deterministic, bounded project tree.
- [x] Add bounded UTF-8 file reading.
- [x] Add bounded, case-insensitive literal text search.
- [x] Exclude common generated directories and sensitive file names.
- [x] Reject traversal, absolute paths, symbolic links, and junctions.
- [x] Add unit tests for limits and path-boundary behavior.
- [ ] Add project selection and inspection controls to the desktop UI.
- [ ] Expose inspection through a schema-validated read-only tool registry.
- [ ] Add security-focused tests for Windows path variants and scan limits.
- [ ] Document manual project-inspection verification.

No file-writing or shell-execution capability is part of M3.
