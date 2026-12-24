"""Bounded, read-only inspection of a user-selected project directory."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath


class ProjectWorkspaceError(ValueError):
    """Raised when a workspace operation violates its safety boundary."""


@dataclass(frozen=True, slots=True)
class WorkspaceLimits:
    max_depth: int = 5
    max_files: int = 500
    max_file_bytes: int = 256 * 1024
    max_read_bytes: int = 64 * 1024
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


class ProjectWorkspace:
    """A project root with strict path confinement and bounded read operations."""

    EXCLUDED_DIRS = frozenset({
        ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
        "node_modules", ".idea", ".vscode", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".tox", "dist", "build", "site-packages",
        ".ssh", ".aws", ".azure", ".gnupg", ".secrets", "secrets",
        ".cache", ".next", ".nuxt", ".turbo", ".parcel-cache", ".gradle",
        "htmlcov", "coverage", "tmp", "temp",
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
        # Return consistent Unix newlines regardless of the host OS or file format.
        return text.replace("\r\n", "\n").replace("\r", "\n")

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
