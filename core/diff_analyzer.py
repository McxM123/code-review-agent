import re
import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field

from core.exceptions import DiffAnalysisError

logger = logging.getLogger(__name__)


@dataclass
class DiffHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: List[str] = field(default_factory=list)
    context_before: List[str] = field(default_factory=list)
    context_after: List[str] = field(default_factory=list)


@dataclass
class FileDiff:
    file_path: str
    old_path: str
    new_path: str
    change_type: str  # added, deleted, modified, renamed
    hunks: List[DiffHunk] = field(default_factory=list)
    additions: int = 0
    deletions: int = 0
    language: str = ""

    @property
    def changed_lines(self) -> List[Tuple[int, str]]:
        lines = []
        for hunk in self.hunks:
            for line in hunk.lines:
                if line.startswith("+") and not line.startswith("+++"):
                    lineno = hunk.new_start
                    lines.append((lineno, line[1:]))
        return lines

    @property
    def added_code(self) -> str:
        return "\n".join(
            line[1:] for hunk in self.hunks for line in hunk.lines
            if line.startswith("+") and not line.startswith("+++")
        )

    @property
    def context_code(self) -> str:
        result = []
        for hunk in self.hunks:
            result.extend(hunk.context_before)
            for line in hunk.lines:
                if line.startswith(" "):
                    result.append(line[1:])
                elif line.startswith("+") and not line.startswith("+++"):
                    result.append(line[1:])
            result.extend(hunk.context_after)
        return "\n".join(result)


@dataclass
class DiffAnalysisResult:
    file_diffs: List[FileDiff] = field(default_factory=list)
    total_additions: int = 0
    total_deletions: int = 0
    files_changed: int = 0
    languages_detected: Dict[str, int] = field(default_factory=dict)

    @property
    def total_changes(self) -> int:
        return self.total_additions + self.total_deletions


class DiffParser:
    HUNK_HEADER_PATTERN = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    FILE_HEADER_PATTERN = re.compile(r"^(?:diff --git a/(.+?) b/(.+?)|--- a/(.+?)|\+\+\+ b/(.+?))")

    EXTENSION_LANGUAGE_MAP = {
        ".py": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".java": "java",
        ".go": "go",
        ".rs": "rust",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".hpp": "cpp",
        ".c": "c",
        ".h": "c",
    }

    def parse(self, diff_text: str) -> DiffAnalysisResult:
        if not diff_text or not diff_text.strip():
            raise DiffAnalysisError(message="Empty diff text provided")

        result = DiffAnalysisResult()
        file_diffs: List[FileDiff] = []
        current_diff: Optional[FileDiff] = None
        current_hunk: Optional[DiffHunk] = None

        for line in diff_text.split("\n"):
            if line.startswith("diff --git"):
                if current_diff:
                    file_diffs.append(current_diff)
                match = re.search(r"diff --git a/(.+?) b/(.+)", line)
                if match:
                    old_path = match.group(1)
                    new_path = match.group(2).strip()
                    change_type = "modified"
                    current_diff = FileDiff(
                        file_path=new_path,
                        old_path=old_path,
                        new_path=new_path,
                        change_type=change_type,
                        language=self._detect_language(new_path),
                    )
                current_hunk = None
                continue

            if line.startswith("--- a/"):
                if current_diff:
                    current_diff.old_path = line[6:]
                continue

            if line.startswith("+++ b/"):
                if current_diff:
                    current_diff.new_path = line[6:]
                    current_diff.file_path = line[6:]
                continue

            if line.startswith("new file"):
                if current_diff:
                    current_diff.change_type = "added"
                continue

            if line.startswith("deleted file"):
                if current_diff:
                    current_diff.change_type = "deleted"
                continue

            if line.startswith("rename from"):
                if current_diff:
                    current_diff.change_type = "renamed"
                continue

            hunk_match = self.HUNK_HEADER_PATTERN.match(line)
            if hunk_match:
                if current_diff and current_hunk:
                    current_diff.hunks.append(current_hunk)

                old_start = int(hunk_match.group(1))
                old_count = int(hunk_match.group(2)) if hunk_match.group(2) else 1
                new_start = int(hunk_match.group(3))
                new_count = int(hunk_match.group(4)) if hunk_match.group(4) else 1

                current_hunk = DiffHunk(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                )
                continue

            if current_hunk is not None:
                if line.startswith("+") and not line.startswith("+++"):
                    current_hunk.lines.append(line)
                    if current_diff:
                        current_diff.additions += 1
                        result.total_additions += 1
                elif line.startswith("-") and not line.startswith("---"):
                    current_hunk.lines.append(line)
                    if current_diff:
                        current_diff.deletions += 1
                        result.total_deletions += 1
                elif line.startswith(" "):
                    current_hunk.lines.append(line)
                elif line.startswith("\\"):
                    pass

        if current_diff and current_hunk:
            current_diff.hunks.append(current_hunk)
        if current_diff:
            file_diffs.append(current_diff)

        result.file_diffs = file_diffs
        result.files_changed = len(file_diffs)
        for fd in file_diffs:
            lang = fd.language
            if lang:
                result.languages_detected[lang] = result.languages_detected.get(lang, 0) + 1

        return result

    def _detect_language(self, file_path: str) -> str:
        for ext, lang in self.EXTENSION_LANGUAGE_MAP.items():
            if file_path.endswith(ext):
                return lang
        return ""

    def get_reviewable_code(self, file_diff: FileDiff, context_lines: int = 3) -> str:
        reviewable = []
        for hunk in file_diff.hunks:
            reviewable.append(f"@@ Lines {hunk.new_start}-{hunk.new_start + hunk.new_count} @@")
            for line in hunk.lines:
                if line.startswith("+"):
                    reviewable.append(line[1:])
                elif line.startswith(" "):
                    reviewable.append(f"  {line[1:]}")
        return "\n".join(reviewable)
