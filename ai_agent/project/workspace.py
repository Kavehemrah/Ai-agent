"""Bounded and approval-aware file operations in a selected project."""

from __future__ import annotations

import fnmatch
import hashlib
import os
import secrets
import stat
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath


class ProjectWorkspaceError(ValueError):
    """Raised when a workspace operation violates its safety boundary."""


@dataclass(frozen=True, slots=True)
class WorkspaceLimits:
    max_depth: int = 5
    max_files: int = 500
    max_file_bytes: int = 256 * 1024
    max_read_bytes: int = 64 * 1024
    max_write_bytes: int = 64 * 1024
    max_search_files: int = 100
    max_search_bytes: int = 2 * 1024 * 1024
    max_search_results: int = 50
    max_result_line_chars: int = 500

    def __post_init__(self) -> None:
        if any(value <= 0 for value in (
            self.max_depth,
            self.max_files,
            self.max_file_bytes,
            self.max_read_bytes,
            self.max_write_bytes,
            self.max_search_files,
            self.max_search_bytes,
            self.max_search_results,
            self.max_result_line_chars,
        )):
            raise ValueError("All workspace limits must be positive.")


@dataclass(frozen=True, slots=True)
class TreeEntry:
    path: str
    kind: str
    size_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class SearchMatch:
    path: str
    line_number: int
    line: str


@dataclass(frozen=True, slots=True)
class SearchResult:
    matches: tuple[SearchMatch, ...]
    files_scanned: int
    files_skipped: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class ProjectMetadata:
    root_name: str
    languages: tuple[str, ...]
    manifests: tuple[str, ...]
    test_configs: tuple[str, ...]
    test_paths: tuple[str, ...]
    entry_points: tuple[str, ...]
    file_count: int
    python_file_count: int
    truncated: bool


class ProjectWorkspace:
    """A project root with strict path confinement and bounded file operations."""

    EXCLUDED_DIRS = frozenset({
        ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
        "node_modules", ".idea", ".vscode", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".tox", "dist", "build", "site-packages",
        ".ssh", ".aws", ".azure", ".gnupg", ".secrets", "secrets",
        ".cache", ".next", ".nuxt", ".turbo", ".parcel-cache", ".gradle",
        "htmlcov", "coverage", "tmp", "temp", ".pyagent-backups",
    })
    SECRET_PATTERNS = (
        ".env", ".env.*", "*.pem", "*.key", "*.p8", "*.p12", "*.pfx",
        "*.kdbx", "*.token", "*credentials*", "*secret*", "*token*",
        "*api_key*", "*apikey*", "id_rsa", "id_ed25519",
    )
    BINARY_SUFFIXES = frozenset({
        ".7z", ".a", ".avi", ".bin", ".bmp", ".class", ".dll", ".doc",
        ".docx", ".exe", ".gif", ".ico", ".jar", ".jpeg", ".jpg",
        ".lib", ".mp3", ".mp4", ".pdf", ".png", ".pyc", ".so",
        ".sqlite", ".sqlite3", ".tar", ".ttf", ".woff", ".woff2",
        ".xls", ".xlsx", ".zip",
    })

    def __init__(
        self,
        root: str | Path,
        *,
        limits: WorkspaceLimits | None = None,
    ) -> None:
        candidate = Path(root).expanduser()
        if not candidate.exists() or not candidate.is_dir():
            raise ProjectWorkspaceError("Project root must be an existing directory.")
        if candidate.is_symlink() or self._is_junction(candidate):
            raise ProjectWorkspaceError("Project root cannot be a symbolic link or junction.")
        self.root = candidate.resolve(strict=True)
        self.limits = limits or WorkspaceLimits()
        self._snapshots: dict[str, tuple[str, str]] = {}

    @staticmethod
    def _is_junction(path: Path) -> bool:
        checker = getattr(path, "is_junction", None)
        return bool(checker()) if checker is not None else False

    @classmethod
    def _is_secret_name(cls, name: str) -> bool:
        lowered = name.casefold()
        return any(fnmatch.fnmatchcase(lowered, pattern) for pattern in cls.SECRET_PATTERNS)

    @classmethod
    def _is_excluded_dir(cls, name: str) -> bool:
        lowered = name.casefold()
        return lowered in cls.EXCLUDED_DIRS or fnmatch.fnmatchcase(
            lowered, "*.egg-info"
        )

    def _relative_path(self, raw_path: str | Path) -> Path:
        text = str(raw_path).strip()
        if not text:
            raise ProjectWorkspaceError("A relative project path is required.")
        windows_path = PureWindowsPath(text)
        if windows_path.is_absolute() or windows_path.drive:
            raise ProjectWorkspaceError("Absolute paths are not allowed.")
        normalized = text.replace("\\", "/")
        relative = Path(normalized)
        if any(part in ("..", "") for part in relative.parts):
            raise ProjectWorkspaceError("Path traversal is not allowed.")
        if any(part in (".",) for part in relative.parts):
            relative = Path(*(part for part in relative.parts if part != "."))
        if any(
            self._is_secret_name(part) or self._is_excluded_dir(part)
            for part in relative.parts[:-1]
        ):
            raise ProjectWorkspaceError("Access to excluded or sensitive paths is denied.")
        if not relative.parts:
            raise ProjectWorkspaceError("A file path is required.")
        return relative

    def _resolve_file(self, raw_path: str | Path) -> Path:
        relative = self._relative_path(raw_path)
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.is_symlink() or self._is_junction(current):
                raise ProjectWorkspaceError("Symbolic links and junctions are not readable.")
            if self._is_secret_name(part):
                raise ProjectWorkspaceError("Access to sensitive files is denied.")
        try:
            resolved = current.resolve(strict=True)
            resolved.relative_to(self.root)
        except (OSError, ValueError) as error:
            raise ProjectWorkspaceError("Path does not resolve inside the project root.") from error
        if not resolved.is_file():
            raise ProjectWorkspaceError("The requested path is not a regular file.")
        if self._is_secret_name(resolved.name):
            raise ProjectWorkspaceError("Access to sensitive files is denied.")
        return resolved

    def _walk_files(self):
        count = 0
        stack: list[tuple[Path, int]] = [(self.root, 0)]
        while stack and count < self.limits.max_files:
            directory, depth = stack.pop()
            try:
                entries = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
            except OSError:
                continue
            directories: list[tuple[Path, int]] = []
            for entry in entries:
                if entry.is_symlink() or self._is_secret_name(entry.name):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if (
                            depth < self.limits.max_depth
                            and not self._is_excluded_dir(entry.name)
                            and not self._is_junction(Path(entry.path))
                        ):
                            directories.append((Path(entry.path), depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    path = Path(entry.path)
                    if path.suffix.casefold() in self.BINARY_SUFFIXES:
                        continue
                    count += 1
                    yield path, entry.stat(follow_symlinks=False).st_size
                    if count >= self.limits.max_files:
                        break
                except OSError:
                    continue
            stack.extend(reversed(directories))

    def tree(self) -> tuple[TreeEntry, ...]:
        """Return a deterministic, bounded file tree without following links."""
        entries: list[TreeEntry] = []
        directories: list[tuple[Path, int]] = [(self.root, 0)]
        file_count = 0
        while directories and file_count < self.limits.max_files:
            directory, depth = directories.pop()
            try:
                children = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
            except OSError:
                continue
            nested: list[tuple[Path, int]] = []
            for child in children:
                if (
                    child.is_symlink()
                    or self._is_secret_name(child.name)
                    or self._is_excluded_dir(child.name)
                ):
                    continue
                child_path = Path(child.path)
                try:
                    if child.is_dir(follow_symlinks=False):
                        if (
                            depth < self.limits.max_depth
                            and not self._is_excluded_dir(child.name)
                            and not self._is_junction(child_path)
                        ):
                            entries.append(
                                TreeEntry(child_path.relative_to(self.root).as_posix(), "directory")
                            )
                            nested.append((child_path, depth + 1))
                    elif (
                        child.is_file(follow_symlinks=False)
                        and child_path.suffix.casefold() not in self.BINARY_SUFFIXES
                    ):
                        stat = child.stat(follow_symlinks=False)
                        entries.append(
                            TreeEntry(
                                child_path.relative_to(self.root).as_posix(),
                                "file",
                                stat.st_size,
                            )
                        )
                        file_count += 1
                        if file_count >= self.limits.max_files:
                            break
                except OSError:
                    continue
            directories.extend(reversed(nested))
        return tuple(entries)

    def read_file(self, path: str | Path) -> str:
        """Read one bounded UTF-8 text file inside the selected project."""
        return self._read_file_content(path)

    def metadata(self) -> ProjectMetadata:
        """Return bounded, filename-based project metadata without executing code."""
        entries = self.tree()
        files = [entry.path for entry in entries if entry.kind == "file"]
        directories = [entry.path for entry in entries if entry.kind == "directory"]
        languages_by_suffix = {
            ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
            ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
            ".go": "Go", ".rs": "Rust", ".cs": "C#", ".c": "C",
            ".h": "C/C++", ".cpp": "C++", ".cc": "C++", ".hpp": "C++",
            ".php": "PHP", ".rb": "Ruby", ".swift": "Swift", ".kt": "Kotlin",
        }
        languages = {
            languages_by_suffix[Path(path).suffix.casefold()]
            for path in files
            if Path(path).suffix.casefold() in languages_by_suffix
        }
        manifest_names = {
            "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt",
            "pipfile", "pipfile.lock", "poetry.lock", "uv.lock", "package.json",
            "package-lock.json", "cargo.toml", "go.mod", "pom.xml",
            "build.gradle", "build.gradle.kts",
        }
        manifests = [
            path for path in files
            if Path(path).name.casefold() in manifest_names
            or (
                Path(path).name.casefold().startswith("requirements-")
                and Path(path).suffix.casefold() == ".txt"
            )
        ]
        test_config_names = {"pytest.ini", "tox.ini", "noxfile.py", ".coveragerc"}
        test_configs = [
            path for path in files if Path(path).name.casefold() in test_config_names
        ]
        test_paths = [
            path for path in (*files, *directories)
            if Path(path).name.casefold() in {"test", "tests"}
            or (
                path in files
                and Path(path).name.casefold().startswith(("test_", "test"))
                and Path(path).suffix.casefold() == ".py"
            )
            or (
                path in files
                and Path(path).name.casefold().endswith("_test.py")
            )
        ]
        entry_names = {"main.py", "app.py", "run.py", "manage.py", "__main__.py"}
        entry_points = [
            path for path in files if Path(path).name.casefold() in entry_names
        ]
        return ProjectMetadata(
            root_name=self.root.name,
            languages=tuple(sorted(languages)),
            manifests=tuple(sorted(manifests, key=str.casefold)),
            test_configs=tuple(sorted(test_configs, key=str.casefold)),
            test_paths=tuple(sorted(test_paths, key=str.casefold)),
            entry_points=tuple(sorted(entry_points, key=str.casefold)),
            file_count=len(files),
            python_file_count=sum(Path(path).suffix.casefold() == ".py" for path in files),
            truncated=len(files) >= self.limits.max_files,
        )

    def _read_file_content(self, path: str | Path) -> str:
        resolved = self._resolve_file(path)
        size = resolved.stat().st_size
        if size > min(self.limits.max_file_bytes, self.limits.max_read_bytes):
            raise ProjectWorkspaceError(
                f"File is too large to read ({size} bytes; limit "
                f"{min(self.limits.max_file_bytes, self.limits.max_read_bytes)} bytes)."
            )
        try:
            content = resolved.read_bytes()
        except OSError as error:
            raise ProjectWorkspaceError("Unable to read the requested file.") from error
        if b"\x00" in content:
            raise ProjectWorkspaceError("Binary files cannot be read as text.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ProjectWorkspaceError("File is not valid UTF-8 text.") from error
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def read_snapshot(self, path: str | Path) -> tuple[str, str]:
        """Retain a bounded file snapshot and return its opaque token."""
        relative = self._relative_path(path).as_posix()
        content = self._read_file_content(path)
        snapshot_id = secrets.token_urlsafe(24)
        if len(self._snapshots) >= 32:
            self._snapshots.pop(next(iter(self._snapshots)))
        self._snapshots[snapshot_id] = (relative, content)
        return content, snapshot_id

    def snapshot_content(self, snapshot_id: str, path: str) -> str:
        """Return the retained original text for a GUI diff preview."""
        snapshot = self._snapshots.get(snapshot_id)
        if snapshot is None or snapshot[0] != self._relative_path(path).as_posix():
            raise ProjectWorkspaceError("The file snapshot is missing or no longer valid.")
        return snapshot[1]

    def _resolve_write_target(
        self, raw_path: str | Path
    ) -> tuple[Path, Path, os.stat_result | None]:
        """Validate a text-file target and its existing parent without following links."""
        relative = self._relative_path(raw_path)
        if any(
            self._is_secret_name(part) or self._is_excluded_dir(part)
            for part in relative.parts
        ):
            raise ProjectWorkspaceError("Writes to excluded or sensitive paths are denied.")
        if relative.suffix.casefold() in self.BINARY_SUFFIXES:
            raise ProjectWorkspaceError("Binary file writes are not supported.")
        parent = self.root
        for part in relative.parts[:-1]:
            parent = parent / part
            if (
                parent.is_symlink()
                or self._is_junction(parent)
                or self._is_reparse_point(parent)
                or not parent.is_dir()
            ):
                raise ProjectWorkspaceError(
                    "Parent directories must exist and cannot be links or reparse points."
                )
        try:
            resolved_parent = parent.resolve(strict=True)
            resolved_parent.relative_to(self.root)
        except (OSError, ValueError) as error:
            raise ProjectWorkspaceError(
                "Target parent does not resolve inside the project root."
            ) from error

        target = resolved_parent / relative.name
        existing_stat: os.stat_result | None = None
        if target.is_symlink() or self._is_junction(target) or self._is_reparse_point(target):
            raise ProjectWorkspaceError("Symbolic links and reparse points cannot be overwritten.")
        if target.exists():
            try:
                existing_stat = target.stat(follow_symlinks=False)
            except OSError as error:
                raise ProjectWorkspaceError(
                    "Unable to inspect the existing target file."
                ) from error
            if not target.is_file() or not stat.S_ISREG(existing_stat.st_mode):
                raise ProjectWorkspaceError("The target must be a regular text file.")
            if getattr(existing_stat, "st_nlink", 1) > 1:
                raise ProjectWorkspaceError("Files with multiple hard links cannot be overwritten.")
            if existing_stat.st_size > self.limits.max_write_bytes:
                raise ProjectWorkspaceError("The existing file exceeds the write size limit.")
        return resolved_parent, target, existing_stat

    @staticmethod
    def _is_reparse_point(path: Path) -> bool:
        """Detect Windows reparse points in addition to ordinary symbolic links."""
        try:
            attributes = path.stat(follow_symlinks=False).st_file_attributes
        except (AttributeError, OSError):
            return False
        return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

    def _create_backup(self, target: Path, parent: Path) -> str:
        """Save exact original bytes in a protected folder beside the target."""
        backup_dir = parent / ".pyagent-backups"
        if backup_dir.exists():
            if (
                backup_dir.is_symlink()
                or self._is_junction(backup_dir)
                or self._is_reparse_point(backup_dir)
                or not backup_dir.is_dir()
            ):
                raise ProjectWorkspaceError("Backup directory is not a safe regular directory.")
        else:
            try:
                backup_dir.mkdir(mode=0o700)
            except OSError as error:
                raise ProjectWorkspaceError(
                    "Unable to create the file backup directory."
                ) from error
        try:
            resolved_backup = backup_dir.resolve(strict=True)
            resolved_backup.relative_to(self.root)
            original_bytes = target.read_bytes()
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
            descriptor, backup_name = tempfile.mkstemp(
                prefix=f"{target.name}.{stamp}.",
                suffix=".bak",
                dir=resolved_backup,
            )
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(original_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            return Path(backup_name).relative_to(self.root).as_posix()
        except (OSError, ValueError) as error:
            raise ProjectWorkspaceError(
                "Unable to create a safe backup of the original file."
            ) from error

    def write_file(
        self,
        path: str | Path,
        content: str,
        *,
        expected_current_content: str | None = None,
    ) -> str:
        """Atomically write text, optionally refusing to replace a stale snapshot."""
        if not isinstance(content, str):
            raise ProjectWorkspaceError("File content must be text.")
        encoded = content.encode("utf-8")
        if len(encoded) > self.limits.max_write_bytes:
            raise ProjectWorkspaceError(
                f"Content is too large ({len(encoded)} bytes; limit "
                f"{self.limits.max_write_bytes} bytes)."
            )

        parent, target, existing_stat = self._resolve_write_target(path)
        temporary_path: Path | None = None
        backup_path: str | None = None
        try:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=".pyagent-write-",
                suffix=".tmp",
                dir=parent,
            )
            temporary_path = Path(temporary_name)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())

            current_parent, current_target, current_stat = self._resolve_write_target(path)
            if current_parent != parent or current_target != target:
                raise ProjectWorkspaceError("Target path changed during the write operation.")
            if (existing_stat is None) != (current_stat is None):
                raise ProjectWorkspaceError("Target file changed during the write operation.")
            if (
                existing_stat is not None
                and current_stat is not None
                and (
                    existing_stat.st_ino != current_stat.st_ino
                    or existing_stat.st_size != current_stat.st_size
                    or existing_stat.st_mtime_ns != current_stat.st_mtime_ns
                )
            ):
                raise ProjectWorkspaceError("Target file changed during the write operation.")

            if expected_current_content is not None:
                try:
                    current_bytes = target.read_bytes()
                    current_text = current_bytes.decode("utf-8-sig")
                except (OSError, UnicodeDecodeError) as error:
                    raise ProjectWorkspaceError(
                        "Unable to verify the original file before applying the edit."
                    ) from error
                current_text = current_text.replace("\r\n", "\n").replace("\r", "\n")
                if current_text != expected_current_content:
                    raise ProjectWorkspaceError(
                        "File changed since it was read; edit was not applied."
                    )
            if existing_stat is not None:
                backup_path = self._create_backup(target, parent)
                os.chmod(temporary_path, stat.S_IMODE(existing_stat.st_mode))
            os.replace(temporary_path, target)
            temporary_path = None
        except ProjectWorkspaceError:
            raise
        except OSError as error:
            raise ProjectWorkspaceError("Unable to atomically write the requested file.") from error
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

        digest = hashlib.sha256(encoded).hexdigest()
        action = "updated" if existing_stat is not None else "created"
        backup_note = f" Backup: {backup_path}." if backup_path else ""
        return (
            f"File {action}: {Path(path).as_posix()} "
            f"({len(encoded)} bytes, SHA-256: {digest}).{backup_note}"
        )

    def edit_file(
        self, path: str | Path, snapshot_id: str, new_content: str
    ) -> str:
        """Apply an approved edit using a retained, path-bound snapshot token."""
        if not isinstance(snapshot_id, str) or not isinstance(new_content, str):
            raise ProjectWorkspaceError("A valid snapshot ID and replacement text are required.")
        relative = self._relative_path(path).as_posix()
        snapshot = self._snapshots.get(snapshot_id)
        if snapshot is None or snapshot[0] != relative:
            raise ProjectWorkspaceError(
                "The file snapshot is missing, expired, or belongs to another path."
            )
        original_content = snapshot[1]
        if original_content == new_content:
            raise ProjectWorkspaceError("The proposed edit does not change the file.")
        result = self.write_file(
            path,
            new_content,
            expected_current_content=original_content,
        )
        self._snapshots.pop(snapshot_id, None)
        return result

    def search_text(self, query: str) -> SearchResult:
        """Case-insensitive literal search with strict file, byte, and result budgets."""
        needle = query.strip().casefold()
        if not needle:
            raise ProjectWorkspaceError("Search text cannot be empty.")
        matches: list[SearchMatch] = []
        files_scanned = 0
        files_skipped = 0
        total_bytes = 0
        truncated = False

        for path, size in self._walk_files():
            if files_scanned >= self.limits.max_search_files:
                truncated = True
                break
            if size > self.limits.max_file_bytes:
                files_skipped += 1
                continue
            if total_bytes + size > self.limits.max_search_bytes:
                truncated = True
                break
            try:
                content = self.read_file(path.relative_to(self.root))
            except ProjectWorkspaceError:
                files_skipped += 1
                continue
            files_scanned += 1
            total_bytes += size
            for line_number, line in enumerate(content.splitlines(), start=1):
                if needle in line.casefold():
                    matches.append(
                        SearchMatch(
                            path.relative_to(self.root).as_posix(),
                            line_number,
                            line[: self.limits.max_result_line_chars],
                        )
                    )
                    if len(matches) >= self.limits.max_search_results:
                        truncated = True
                        break
            if len(matches) >= self.limits.max_search_results:
                break

        return SearchResult(tuple(matches), files_scanned, files_skipped, truncated)
