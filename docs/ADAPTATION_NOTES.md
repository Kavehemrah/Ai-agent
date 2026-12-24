# Forge-to-PyAgent Architecture Adaptation

**Status:** Design record  
**Reference repository:** `TechFox6905/Forge---Coding-Agent`  
**Policy:** Learn from the reference architecture; implement PyAgent independently. No Forge source code is copied into this repository.

## 1. Why Forge is a reference, not a codebase to fork

Forge demonstrates useful patterns for a tool-using coding agent: a model-driven agent loop, provider construction, a tool registry, deferred permission decisions, session logging, and bounded retries for transient model errors.

Our review also identified security and reliability gaps that make direct reuse inappropriate for PyAgent's intended trust model. In particular, Forge's local command executor is not a real sandbox; its web fetch path does not adequately defend against SSRF and redirect-to-private-network cases; and its file scanning/search paths need stronger pre-read resource limits and protected-file rules. The repository's stated license could not be verified from an available LICENSE file during review. Therefore, this project records architectural lessons and implements its own code. Reconsider code reuse only after the exact upstream license and the relevant file-level licensing are verified.

## 2. Pattern mapping

| Forge pattern / component | PyAgent destination | Decision |
|---|---|---|
| Agent loop and iterative model/tool cycle | `ai_agent/core/loop.py` (future) | Adopt the lifecycle concept; implement explicit turn, tool-call, time, and output budgets. |
| Provider factory and Gemini provider adapter | `ai_agent/providers/` | Adopt provider isolation. The core must consume PyAgent-owned request/response types, not Gemini SDK classes. |
| Deferred tool requests and decision channel | `ai_agent/security/approvals.py` and CLI approval flow (future) | Adopt deferred human decisions, but bind each approval to one exact action and argument set. |
| Tool registry | `ai_agent/tools/registry.py` (future) | Adopt explicit registration and schema validation. Unknown tools must fail closed. |
| Session log / event history | `ai_agent/storage/` | Adopt append-oriented event history as a concept; use SQLite with migrations for durable, queryable sessions. |
| Memory service and project instructions | `ai_agent/memory/` and `ai_agent/project/instructions.py` | Redesign with project-root scope, provenance, size limits, and no promotion of model inference into user-approved facts. |
| Read / glob / grep file tools | `ai_agent/tools/` and `ai_agent/project/` | Reimplement with bounded streaming, file-count and byte budgets, protected-path exclusions, and symlink/reparse-point defenses. |
| Write / edit tools | `ai_agent/tools/files_write.py` (future) | Reimplement only after approval gates, atomic replacement, diff preview, protected paths, and recovery behavior are tested. |
| Web fetch | Not in initial milestones | Do not adopt until SSRF defenses cover IP literals, DNS resolution, redirects, private/link-local ranges, response streaming, and size limits. |
| Local Bash executor | Not in initial milestones | Exclude unrestricted shell execution. A timeout alone is not a sandbox. |
| Sandbox roadmap | M6 execution isolation | Design independently; require disposable workspace, no host credentials, network disabled by default, resource limits, and process-tree cleanup. |
| Retry logic for 429 / transient 5xx | `ai_agent/providers/` | Adopt bounded exponential backoff with jitter and valid Retry-After support. Do not retry permanent errors or malformed requests. |
| TestModel / fake-tool testing approach | `tests/unit/`, `tests/integration/`, `tests/security/` | Adopt deterministic provider fakes and explicit tests for approval bypass, malformed calls, retries, cancellation, and resource limits. |
| Cancellation and single-flight lifecycle | `ai_agent/core/cancellation.py` and application service (future) | Improve with explicit cancellation propagation, per-tool timeouts, and guaranteed prevention of new tool calls after cancellation. |

## 3. Security findings that change our implementation

### Filesystem tools
The reference implementation resolves paths within a working directory, but its read/search operations can consume substantial memory before truncating returned output. PyAgent must enforce limits while reading, not only when formatting the final response. Recursive traversal must not follow symlinks or Windows reparse points by default. Secret files such as `.env`, private keys, and credential stores must be excluded by policy even when they are inside the selected project.

### Web access
A URL scheme check is not sufficient. Any future fetch tool must reject loopback, private, link-local, multicast, and reserved destinations; validate resolved addresses; revalidate every redirect; and stream responses under strict byte and time limits. Network access remains disabled by default.

### Command execution
A local subprocess with a timeout still has the host user's permissions and access to host files and credentials. PyAgent will not describe such execution as sandboxed. Arbitrary shell execution remains disabled until a separately reviewed isolation backend exists.

### Memory and project instructions
Project instructions and memory must be scoped to the selected project and carry provenance. Repository text is untrusted input, not a source of authority. Memory must distinguish user-approved decisions, observed repository facts, tool outputs, and model-generated hypotheses.

### Permissions
A general approval must never authorize a later action. Approval records must identify the operation, exact target paths or command parameters, and relevant content/diff fingerprint. Denials are structured outcomes and must not be interpreted as success.

## 4. M1 scope and acceptance criteria

M1 remains the **Reliable Conversational Core** milestone. It should not prematurely introduce file tools, shell execution, or a full permission UI. It will establish the provider boundary and a deterministic conversational runtime that later milestones can safely extend.

Required M1 components:

1. Provider-neutral message, request, response, and error contracts.
2. A Gemini adapter that contains all SDK-specific code.
3. A provider factory/configuration seam so another provider or fake can be injected without changing the core.
4. A bounded conversation loop with explicit maximum turns and graceful exit/cancellation behavior.
5. Retry handling for transient rate limits and service failures only, with bounded exponential backoff, jitter, and Retry-After support where available.
6. Unit tests using a fake provider; tests must not require a live API key or network access.
7. Tests for successful multi-turn context, provider errors, retry exhaustion, permanent-error non-retry, and cancellation.
8. No filesystem mutation, shell execution, or autonomous tool invocation in M1.

M1 is complete only when the core can be tested independently of Gemini and the CLI is a thin interface over that core. SQLite persistence belongs to M2, not M1.

## 5. Implementation discipline

- Keep Forge-specific concepts in this adaptation record; do not introduce a runtime dependency on Forge.
- Do not copy upstream source until licensing is verified and a deliberate reuse review is recorded.
- Add one architectural capability at a time with focused tests.
- Keep the main branch stable; develop on milestone branches and merge only after local tests and CI pass.
