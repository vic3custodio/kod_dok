"""Repository cloning, file discovery, and structure analysis."""

import logging
import os
import re
import subprocess
from pathlib import Path
from fnmatch import fnmatch

from .config import RepoConfig
from .models import FileInfo, FileType, RepoStructure

logger = logging.getLogger(__name__)

# Extension to language mapping
EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript (React)",
    ".jsx": "JavaScript (React)",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".c": "C",
    ".cpp": "C++",
    ".h": "C/C++ Header",
    ".hpp": "C++ Header",
    ".cs": "C#",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".scala": "Scala",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sql": "SQL",
    ".sh": "Shell",
    ".bash": "Bash",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".json": "JSON",
    ".md": "Markdown",
    ".txt": "Text",
    ".cfg": "Config",
    ".ini": "INI",
    ".dockerfile": "Dockerfile",
    ".makefile": "Makefile",
    ".cmake": "CMake",
}


def parse_repo_url(url: str) -> tuple[str, str, str]:
    """Parse a repository URL into (platform, owner, repo_name).

    Supports formats:
        - https://github.com/owner/repo
        - https://github.com/owner/repo.git
        - github.com/owner/repo
        - owner/repo (assumes GitHub)
    """
    url = url.strip().rstrip("/")

    # Remove .git suffix
    if url.endswith(".git"):
        url = url[:-4]

    # Full URL pattern
    match = re.match(
        r"(?:https?://)?(?:www\.)?(github\.com|gitlab\.com|bitbucket\.org)/([^/]+)/([^/]+)",
        url,
    )
    if match:
        platform = match.group(1)
        owner = match.group(2)
        name = match.group(3)
        return platform, owner, name

    # Short format: owner/repo
    match = re.match(r"^([^/]+)/([^/]+)$", url)
    if match:
        return "github.com", match.group(1), match.group(2)

    raise ValueError(f"Cannot parse repository URL: {url}")


def clone_repo(url: str, config: RepoConfig) -> str:
    """Clone a repository and return the local path."""
    platform, owner, name = parse_repo_url(url)

    # Normalize the clone URL
    if not url.startswith("http"):
        clone_url = f"https://{platform}/{owner}/{name}.git"
    else:
        clone_url = url.rstrip("/")
        if not clone_url.endswith(".git"):
            clone_url += ".git"

    local_path = os.path.join(config.clone_dir, platform, owner, name)

    if os.path.exists(local_path):
        logger.info("Repository already cloned at %s, pulling latest...", local_path)
        try:
            subprocess.run(
                ["git", "-C", local_path, "pull", "--ff-only"],
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (subprocess.TimeoutExpired, subprocess.SubprocessError) as e:
            logger.warning("Git pull failed, using existing clone: %s", e)
        return local_path

    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    logger.info("Cloning %s to %s...", clone_url, local_path)

    result = subprocess.run(
        ["git", "clone", "--depth", "1", clone_url, local_path],
        capture_output=True,
        text=True,
        timeout=300,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Git clone failed: {result.stderr}")

    return local_path


def clone_or_use_local(repo_path_or_url: str, config: RepoConfig) -> str:
    """Clone a remote repo or validate a local path."""
    # Check if it's a local directory
    if os.path.isdir(repo_path_or_url):
        return os.path.abspath(repo_path_or_url)

    return clone_repo(repo_path_or_url, config)


def _classify_file(path: str, extension: str) -> FileType:
    """Classify a file based on its path and extension."""
    lower_path = path.lower()

    # Test files
    if any(
        p in lower_path
        for p in ["test", "tests", "spec", "specs", "__tests__", "_test", "_spec"]
    ):
        return FileType.TEST

    # Documentation
    if extension in (".md", ".txt", ".rst") or lower_path.startswith("docs/") or lower_path.startswith("doc/"):
        return FileType.DOCS

    # Config files
    if extension in (
        ".yaml", ".yml", ".toml", ".json", ".cfg", ".ini",
        ".dockerfile", ".makefile", ".cmake",
    ) or any(
        name in os.path.basename(lower_path)
        for name in [
            "dockerfile", "makefile", "cmakelists", ".env", ".gitignore",
            "pyproject", "setup.py", "setup.cfg", "package.json",
            "tsconfig", "webpack", "vite", "rollup",
        ]
    ):
        return FileType.CONFIG

    # Build scripts
    if extension in (".sh", ".bash", ".bat", ".ps1"):
        return FileType.BUILD

    # Source code
    if extension in (
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs",
        ".rb", ".php", ".c", ".cpp", ".h", ".hpp", ".cs", ".swift",
        ".kt", ".scala", ".vue", ".svelte", ".html", ".css", ".scss", ".sql",
    ):
        return FileType.SOURCE

    return FileType.OTHER


def _should_include(
    path: str,
    filename: str,
    config: RepoConfig,
) -> bool:
    """Check if a file should be included in analysis."""
    # Check excluded directories
    parts = Path(path).parts
    for part in parts:
        for excl in config.exclude_dirs:
            if fnmatch(part, excl):
                return False

    # Check excluded files
    for excl in config.exclude_files:
        if fnmatch(filename, excl):
            return False

    # Check extension
    ext = os.path.splitext(filename)[1].lower()
    if not ext:
        # Include known extensionless files
        known = {"makefile", "dockerfile", "rakefile", "gemfile", "procfile"}
        return filename.lower() in known

    return ext in config.include_extensions


def discover_files(repo_path: str, config: RepoConfig) -> list[FileInfo]:
    """Walk a repository directory and collect file information."""
    files: list[FileInfo] = []
    repo_path = os.path.abspath(repo_path)

    for root, dirs, filenames in os.walk(repo_path):
        # Prune excluded directories in-place for efficiency
        dirs[:] = [
            d for d in dirs
            if not any(fnmatch(d, excl) for excl in config.exclude_dirs)
        ]

        for filename in sorted(filenames):
            abs_path = os.path.join(root, filename)
            rel_path = os.path.relpath(abs_path, repo_path)

            if not _should_include(rel_path, filename, config):
                continue

            # Check file size
            try:
                size = os.path.getsize(abs_path)
            except OSError:
                continue
            if size > config.max_file_size_kb * 1024:
                continue

            # Read content
            try:
                with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except (OSError, UnicodeDecodeError):
                continue

            ext = os.path.splitext(filename)[1].lower()
            if not ext:
                ext = f".{filename.lower()}"

            language = EXTENSION_LANGUAGE_MAP.get(ext, "Unknown")
            file_type = _classify_file(rel_path, ext)

            files.append(FileInfo(
                path=rel_path,
                extension=ext,
                size_bytes=size,
                content=content,
                file_type=file_type,
                language=language,
            ))

            if len(files) >= config.max_files:
                logger.warning("Reached max file limit (%d), stopping scan.", config.max_files)
                return files

    return files


def build_tree(files: list[FileInfo]) -> str:
    """Build an ASCII tree representation of the file structure."""
    if not files:
        return ""

    tree_dict: dict = {}
    for f in files:
        parts = Path(f.path).parts
        current = tree_dict
        for part in parts:
            current = current.setdefault(part, {})

    lines: list[str] = []

    def _render(node: dict, prefix: str = "", is_last: bool = True):
        items = sorted(node.items())
        for i, (name, children) in enumerate(items):
            last = i == len(items) - 1
            connector = "└── " if last else "├── "
            lines.append(f"{prefix}{connector}{name}")
            extension = "    " if last else "│   "
            if children:
                _render(children, prefix + extension, last)

    _render(tree_dict)
    return "\n".join(lines)


def compute_language_stats(files: list[FileInfo]) -> dict[str, int]:
    """Compute file count per programming language."""
    stats: dict[str, int] = {}
    for f in files:
        if f.file_type == FileType.SOURCE:
            stats[f.language] = stats.get(f.language, 0) + 1
    return dict(sorted(stats.items(), key=lambda x: -x[1]))


def analyze_repo(repo_path_or_url: str, config: RepoConfig | None = None) -> RepoStructure:
    """Full repo analysis pipeline: clone → discover → analyze."""
    if config is None:
        config = RepoConfig()

    # Determine repo name
    if os.path.isdir(repo_path_or_url):
        name = os.path.basename(os.path.abspath(repo_path_or_url))
        url = ""
        local_path = os.path.abspath(repo_path_or_url)
    else:
        _, _, name = parse_repo_url(repo_path_or_url)
        url = repo_path_or_url
        local_path = clone_or_use_local(repo_path_or_url, config)

    logger.info("Discovering files in %s...", local_path)
    files = discover_files(local_path, config)
    logger.info("Found %d files.", len(files))

    tree = build_tree(files)
    languages = compute_language_stats(files)
    total_lines = sum(f.content.count("\n") + 1 for f in files)

    return RepoStructure(
        name=name,
        url=url,
        local_path=local_path,
        files=files,
        tree=tree,
        languages=languages,
        total_files=len(files),
        total_lines=total_lines,
    )
