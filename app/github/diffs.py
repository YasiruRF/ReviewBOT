import re
from pathlib import PurePosixPath

_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

_SKIP_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
}

_SKIP_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".mp3",
    ".pyc",
    ".so",
    ".dll",
    ".exe",
    ".min.js",
    ".min.css",
    ".map",
}

_EXT_TO_LANGUAGE = {
    ".py": "python",
    ".java": "java",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".h": "cpp",
    ".c": "c",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".kt": "kotlin",
    ".swift": "swift",
    ".sql": "sql",
    ".sh": "shell",
    ".yml": "yaml",
    ".yaml": "yaml",
}


def detect_language(file_path: str) -> str:
    ext = PurePosixPath(file_path).suffix.lower()
    return _EXT_TO_LANGUAGE.get(ext, "unknown")


def should_skip_file(file_path: str) -> bool:
    p = PurePosixPath(file_path)
    if p.name in _SKIP_FILENAMES:
        return True
    lower_path = file_path.lower()
    if any(part in {"node_modules", "vendor", "dist", "build", ".next", "__pycache__"} for part in p.parts):
        return True
    for ext in _SKIP_EXTENSIONS:
        if lower_path.endswith(ext):
            return True
    return False


def parse_patch_right_lines(patch: str) -> dict[int, str]:
    """
    Parse a unified diff patch and return a mapping of valid RIGHT-side (new file)
    line numbers to their line text. Only lines present inside diff hunks are valid
    targets for GitHub inline PR review comments.
    """
    if not patch:
        return {}

    valid_lines: dict[int, str] = {}
    current_new_line: int | None = None

    for raw_line in patch.splitlines():
        hunk_match = _HUNK_HEADER_RE.match(raw_line)
        if hunk_match:
            current_new_line = int(hunk_match.group(1))
            continue

        if current_new_line is None:
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            valid_lines[current_new_line] = raw_line[1:]
            current_new_line += 1
        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            # Deleted line only exists on LEFT side
            continue
        elif raw_line.startswith("\\"):
            # "\ No newline at end of file"
            continue
        else:
            # Context line (leading space or empty)
            text = raw_line[1:] if raw_line.startswith(" ") else raw_line
            valid_lines[current_new_line] = text
            current_new_line += 1

    return valid_lines
