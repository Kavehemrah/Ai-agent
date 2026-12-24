"""Bounded project tools with approval-gated file writes."""

from ai_agent.project import ProjectWorkspace
from ai_agent.security.approvals import ApprovalGate
from ai_agent.tools.registry import ToolDefinition, ToolRegistry


def create_workspace_registry(
    workspace: ProjectWorkspace,
    *,
    max_result_chars: int = 12_000,
    approval_gate: ApprovalGate | None = None,
) -> ToolRegistry:
    """Build the exact tool set available for one selected project."""
    definitions = [
        ToolDefinition(
            name="list_project_files",
            description="List files and directories in the selected project.",
            parameters={"type": "object", "properties": {}, "required": []},
            handler=lambda: "\\n".join(
                f"{entry.kind}: {entry.path}"
                for entry in workspace.tree()
            ) or "پروژه خالی است.",
        ),
        ToolDefinition(
            name="read_project_file",
            description="Read a bounded UTF-8 text file by project-relative path.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=workspace.read_file,
        ),
        ToolDefinition(
            name="search_project_text",
            description="Search literal text in readable project files.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            handler=lambda query: _format_search(workspace, query),
        ),
        ToolDefinition(
            name="edit_project_file",
            description=(
                "Immediately call this tool when the user requests editing "
                "an existing project file. "
                "Do not ask for a separate chat confirmation; the GUI "
                "displays the unified diff and requests explicit approval "
                "before applying the edit. "
                "Use the exact original content returned by read_project_file."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "original_content": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "original_content", "content"],
            },
            handler=lambda path, original_content, content: workspace.edit_file(
                path, original_content, content
            ),
            requires_approval=True,
        ),
        ToolDefinition(
            name="write_project_file",
            description=(
                "Create or replace a UTF-8 text file in the selected project. "
                "Requires explicit user approval for the exact path and content."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            handler=workspace.write_file,
            requires_approval=True,
        ),
    ]
    return ToolRegistry(
        definitions,
        max_result_chars=max_result_chars,
        approval_gate=approval_gate,
    )


def _format_search(workspace: ProjectWorkspace, query: str) -> str:
    result = workspace.search_text(query)
    lines = [
        f"{match.path}:{match.line_number}: {match.line}"
        for match in result.matches
    ]
    summary = (
        f"فایل‌های بررسی‌شده: {result.files_scanned}؛ "
        f"فایل‌های ردشده: {result.files_skipped}؛ "
        f"نتیجه ناقص: {'بله' if result.truncated else 'خیر'}"
    )
    return "\\n".join([summary, *lines])
