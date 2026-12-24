import pytest

from ai_agent.project.workspace import (
    ProjectWorkspace,
    ProjectWorkspaceError,
    WorkspaceLimits,
)


def test_tree_lists_project_files_and_excludes_generated_and_secret_paths(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / ".venv").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hello')", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=do-not-read", encoding="utf-8")
    (tmp_path / ".venv" / "hidden.py").write_text("ignored", encoding="utf-8")

    entries = ProjectWorkspace(tmp_path).tree()
    paths = {entry.path for entry in entries}

    assert "src" in paths
    assert "src/app.py" in paths
    assert ".env" not in paths
    assert ".venv/hidden.py" not in paths


def test_read_file_returns_utf8_content_within_limits(tmp_path):
    (tmp_path / "README.md").write_text("سلام\nPyAgent", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    assert workspace.read_file("README.md") == "سلام\nPyAgent"


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "..\\outside.txt",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "\\\\server\\share\\file.txt",
    ],
)
def test_read_file_rejects_paths_outside_workspace(tmp_path, path):
    workspace = ProjectWorkspace(tmp_path)

    with pytest.raises(ProjectWorkspaceError):
        workspace.read_file(path)


def test_read_file_rejects_secret_files_and_oversized_files(tmp_path):
    (tmp_path / ".env.local").write_text("SECRET=value", encoding="utf-8")
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id_rsa").write_text("PRIVATE KEY", encoding="utf-8")
    (tmp_path / "large.txt").write_text("x" * 100, encoding="utf-8")
    workspace = ProjectWorkspace(
        tmp_path,
        limits=WorkspaceLimits(max_file_bytes=128, max_read_bytes=32),
    )

    with pytest.raises(ProjectWorkspaceError, match="sensitive"):
        workspace.read_file(".env.local")
    with pytest.raises(ProjectWorkspaceError, match="too large"):
        workspace.read_file("large.txt")
    with pytest.raises(ProjectWorkspaceError):
        workspace.read_file(".ssh/id_rsa")


def test_search_text_returns_bounded_literal_matches(tmp_path):
    (tmp_path / "one.py").write_text("alpha\nNeedle here\nomega", encoding="utf-8")
    (tmp_path / "two.py").write_text("needle again", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    result = workspace.search_text("NEEDLE")

    assert [(item.path, item.line_number) for item in result.matches] == [
        ("one.py", 2),
        ("two.py", 1),
    ]
    assert result.files_scanned == 2
    assert result.truncated is False


def test_search_enforces_file_and_result_budgets(tmp_path):
    for index in range(4):
        (tmp_path / f"{index}.txt").write_text("needle", encoding="utf-8")
    workspace = ProjectWorkspace(
        tmp_path,
        limits=WorkspaceLimits(max_search_files=2, max_search_results=10),
    )

    result = workspace.search_text("needle")

    assert len(result.matches) == 2
    assert result.files_scanned == 2
    assert result.truncated is True


def test_symlink_is_not_followed_or_read(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = tmp_path / "escape.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available in this environment.")

    workspace = ProjectWorkspace(tmp_path)
    assert "escape.txt" not in {entry.path for entry in workspace.tree()}
    with pytest.raises(ProjectWorkspaceError):
        workspace.read_file("escape.txt")


def test_workspace_requires_an_existing_directory(tmp_path):
    with pytest.raises(ProjectWorkspaceError):
        ProjectWorkspace(tmp_path / "missing")


def test_workspace_rejects_non_positive_limits(tmp_path):
    with pytest.raises(ValueError):
        WorkspaceLimits(max_files=0)



def test_tree_and_search_exclude_generated_egg_info_directories(tmp_path):
    generated = tmp_path / "ai_agent.egg-info"
    generated.mkdir()
    (generated / "PKG-INFO").write_text("needle generated metadata", encoding="utf-8")
    (tmp_path / "app.py").write_text("needle in source", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    paths = {entry.path for entry in workspace.tree()}
    result = workspace.search_text("needle")

    assert not any("egg-info" in path for path in paths)
    assert [match.path for match in result.matches] == ["app.py"]
    with pytest.raises(ProjectWorkspaceError):
        workspace.read_file("ai_agent.egg-info/PKG-INFO")


def test_tree_excludes_common_generated_directories_case_insensitively(tmp_path):
    for name in ("HTMLCOV", ".cache", ".next", "coverage"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "generated.py").write_text("generated", encoding="utf-8")

    paths = {entry.path for entry in ProjectWorkspace(tmp_path).tree()}

    assert paths == set()



def test_write_file_creates_and_atomically_replaces_text_file(tmp_path):
    (tmp_path / "src").mkdir()
    workspace = ProjectWorkspace(tmp_path)

    created = workspace.write_file("src/new.py", "print('first')\n")
    assert "created" in created
    assert (tmp_path / "src" / "new.py").read_text(encoding="utf-8") == "print('first')\n"

    updated = workspace.write_file("src/new.py", "print('second')\n")
    assert "updated" in updated
    assert (tmp_path / "src" / "new.py").read_text(encoding="utf-8") == "print('second')\n"


@pytest.mark.parametrize(
    "path",
    [
        "../outside.py",
        ".env",
        "secrets.txt",
        ".git/config",
        ".git",
        ".venv/new.py",
        "missing-dir/new.py",
        "binary.exe",
    ],
)
def test_write_file_rejects_unsafe_or_invalid_targets(tmp_path, path):
    workspace = ProjectWorkspace(tmp_path)

    with pytest.raises(ProjectWorkspaceError):
        workspace.write_file(path, "content")


def test_write_file_rejects_symlink_target_and_parent(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.py"
    outside.write_text("outside", encoding="utf-8")
    (tmp_path / "linked-parent").mkdir()
    try:
        (tmp_path / "escape.py").symlink_to(outside)
        (tmp_path / "linked-parent-link").symlink_to(
            tmp_path / "linked-parent", target_is_directory=True
        )
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available in this environment.")

    workspace = ProjectWorkspace(tmp_path)
    with pytest.raises(ProjectWorkspaceError):
        workspace.write_file("escape.py", "overwrite")
    with pytest.raises(ProjectWorkspaceError):
        workspace.write_file("linked-parent-link/other.py", "write")


def test_write_file_enforces_content_budget_without_changing_existing_file(tmp_path):
    (tmp_path / "app.py").write_text("original", encoding="utf-8")
    workspace = ProjectWorkspace(
        tmp_path,
        limits=WorkspaceLimits(max_write_bytes=8),
    )

    with pytest.raises(ProjectWorkspaceError, match="too large"):
        workspace.write_file("app.py", "replacement is too long")

    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "original"


def test_write_file_rejects_non_text_content(tmp_path):
    workspace = ProjectWorkspace(tmp_path)

    with pytest.raises(ProjectWorkspaceError, match="text"):
        workspace.write_file("app.py", b"not text")



def test_edit_file_applies_change_only_when_original_snapshot_matches(tmp_path):
    target = tmp_path / "app.py"
    original = "print('before')\n"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    _, snapshot_id = workspace.read_snapshot("app.py")
    result = workspace.edit_file("app.py", snapshot_id, "print('after')\n")

    assert "updated" in result
    assert target.read_text(encoding="utf-8") == "print('after')\n"


def test_edit_file_rejects_stale_snapshot_without_overwriting_user_change(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("print('original')\n", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    _, snapshot_id = workspace.read_snapshot("app.py")
    target.write_text("print('user change')\n", encoding="utf-8")

    with pytest.raises(ProjectWorkspaceError, match="changed since it was read"):
        workspace.edit_file(
            "app.py",
            snapshot_id,
            "print('agent proposal')\n",
        )

    assert target.read_text(encoding="utf-8") == "print('user change')\n"


def test_read_snapshot_retains_content_and_binds_token_to_path(tmp_path):
    (tmp_path / "one.py").write_text("print('one')", encoding="utf-8")
    (tmp_path / "two.py").write_text("print('two')", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    content, snapshot_id = workspace.read_snapshot("one.py")

    assert content == "print('one')"
    assert workspace.snapshot_content(snapshot_id, "one.py") == content
    with pytest.raises(ProjectWorkspaceError, match="snapshot"):
        workspace.snapshot_content(snapshot_id, "two.py")


def test_existing_file_is_backed_up_before_replacement(tmp_path):
    target = tmp_path / "src.py"
    original = b"original\r\nbytes\x00"
    target.write_bytes(original)
    workspace = ProjectWorkspace(tmp_path)

    result = workspace.write_file("src.py", "replacement")

    backups = list((tmp_path / ".pyagent-backups").glob("src.py.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original
    assert target.read_text(encoding="utf-8") == "replacement"
    assert ".pyagent-backups/" in result
    assert ".pyagent-backups" not in {entry.path for entry in workspace.tree()}
    with pytest.raises(ProjectWorkspaceError):
        workspace.read_file(".pyagent-backups/" + backups[0].name)


def test_new_file_does_not_create_backup(tmp_path):
    workspace = ProjectWorkspace(tmp_path)

    result = workspace.write_file("new.py", "new content")

    assert "Backup:" not in result
    assert not (tmp_path / ".pyagent-backups").exists()


def test_edit_file_uses_snapshot_and_creates_backup(tmp_path):
    target = tmp_path / "app.py"
    original = "print('before')\n"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)
    _, snapshot_id = workspace.read_snapshot("app.py")

    result = workspace.edit_file("app.py", snapshot_id, "print('after')\n")

    backups = list((tmp_path / ".pyagent-backups").glob("app.py.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == original
    assert "Backup:" in result


def test_edit_file_rejects_reused_or_unknown_snapshot(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("before", encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)
    _, snapshot_id = workspace.read_snapshot("app.py")
    workspace.edit_file("app.py", snapshot_id, "after")

    with pytest.raises(ProjectWorkspaceError, match="snapshot"):
        workspace.edit_file("app.py", snapshot_id, "third")



def test_backup_failure_aborts_replacement(tmp_path, monkeypatch):
    target = tmp_path / "app.py"
    original = "keep this version"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)

    def fail_backup(*args, **kwargs):
        raise ProjectWorkspaceError("backup unavailable")

    monkeypatch.setattr(workspace, "_create_backup", fail_backup)
    with pytest.raises(ProjectWorkspaceError, match="backup unavailable"):
        workspace.write_file("app.py", "replacement")

    assert target.read_text(encoding="utf-8") == original


def test_metadata_detects_python_project_structure_without_reading_files(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'", encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("pytest", encoding="utf-8")
    (tmp_path / "main.py").write_text("raise RuntimeError('must not execute')", encoding="utf-8")
    (tmp_path / "src" / "module.py").write_text("VALUE = 1", encoding="utf-8")
    (tmp_path / "tests" / "test_module.py").write_text("def test_ok(): pass", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=value", encoding="utf-8")

    metadata = ProjectWorkspace(tmp_path).metadata()

    assert metadata.root_name == tmp_path.name
    assert metadata.languages == ("Python",)
    assert metadata.manifests == ("pyproject.toml", "requirements-dev.txt")
    assert metadata.test_paths == ("tests", "tests/test_module.py")
    assert metadata.entry_points == ("main.py",)
    assert metadata.python_file_count == 3
    assert ".env" not in metadata.manifests
    assert metadata.truncated is False


def test_metadata_reports_multiple_languages_and_bounded_scan(tmp_path):
    (tmp_path / "app.py").write_text("pass", encoding="utf-8")
    (tmp_path / "app.ts").write_text("export {}", encoding="utf-8")
    (tmp_path / "extra.txt").write_text("more", encoding="utf-8")
    workspace = ProjectWorkspace(
        tmp_path,
        limits=WorkspaceLimits(max_files=2),
    )

    metadata = workspace.metadata()

    assert metadata.languages == ("Python", "TypeScript")
    assert metadata.file_count == 2
    assert metadata.truncated is True
