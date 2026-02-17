"""MCP Server for KodDok — exposes code analysis tools to VS Code Copilot.

Instead of calling an external LLM, this MCP server provides tools that give
Copilot all the context it needs (repo structure, file contents, etc.) and
Copilot uses its own built-in model to generate the documentation.

Usage:
    kod_dok mcp              # start MCP server (stdio transport)
    python -m kod_dok mcp    # alternative
"""

import json
import logging
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .config import AppConfig, RepoConfig
from .models import FileType
from .repo_analyzer import (
    analyze_repo,
    build_tree,
    clone_or_use_local,
    compute_language_stats,
    discover_files,
    parse_repo_url,
)

logger = logging.getLogger(__name__)

# ── MCP Server ───────────────────────────────────────────────────────────────

mcp = FastMCP(
    "kod_dok",
    instructions="""KodDok — AI-powered code documentation generator.

You are a documentation agent. Use these tools to analyze code repositories and
generate comprehensive wiki-style documentation with Mermaid diagrams.

Typical workflow:
1. Use `analyze_repo` to get the repository structure and language breakdown.
2. Use `get_files_content` to read key source files (start with entry points, main modules).
3. Generate documentation in Markdown with Mermaid diagrams for architecture.
4. Use `save_wiki_page` to save each wiki page to disk.

When generating documentation, always include:
- Project overview and purpose
- Tech stack and dependencies
- Architecture overview with Mermaid diagrams (```mermaid blocks)
- Module/component documentation
- How to get started / run the project
""",
)

# Cache analyzed repos in memory
_repo_cache: dict[str, dict] = {}


# ── Tools ────────────────────────────────────────────────────────────────────

@mcp.tool()
def analyze_repository(repo_path_or_url: str) -> str:
    """Analyze a code repository structure, languages, and file listing.

    Args:
        repo_path_or_url: A GitHub/GitLab/Bitbucket URL (e.g. https://github.com/owner/repo)
                          or a local filesystem path to a repository.

    Returns:
        JSON with repository name, file tree, language stats, and file listing.
    """
    config = RepoConfig()
    repo = analyze_repo(repo_path_or_url, config)

    # Build file listing with metadata
    file_list = []
    for f in repo.files:
        file_list.append({
            "path": f.path,
            "language": f.language,
            "type": f.file_type.value,
            "size_bytes": f.size_bytes,
            "lines": f.content.count("\n") + 1,
        })

    result = {
        "name": repo.name,
        "url": repo.url,
        "local_path": repo.local_path,
        "total_files": repo.total_files,
        "total_lines": repo.total_lines,
        "languages": repo.languages,
        "tree": repo.tree,
        "files": file_list,
    }

    # Cache for later use
    _repo_cache[repo_path_or_url] = {
        "repo": repo,
        "config": config,
    }

    return json.dumps(result, indent=2)


@mcp.tool()
def get_files_content(
    repo_path_or_url: str,
    file_paths: list[str],
    max_lines_per_file: int = 500,
) -> str:
    """Read the content of specific files from a repository.

    Use this after analyze_repository to read key files for documentation.
    Start with entry points, main modules, and config files.

    Args:
        repo_path_or_url: The same repo URL or path used in analyze_repository.
        file_paths: List of relative file paths to read (from the file listing).
        max_lines_per_file: Maximum lines to return per file (default 500). Truncates large files.

    Returns:
        JSON with file path, language, and content for each requested file.
    """
    # Resolve repo local path
    if repo_path_or_url in _repo_cache:
        local_path = _repo_cache[repo_path_or_url]["repo"].local_path
    elif os.path.isdir(repo_path_or_url):
        local_path = os.path.abspath(repo_path_or_url)
    else:
        config = RepoConfig()
        local_path = clone_or_use_local(repo_path_or_url, config)

    results = []
    for rel_path in file_paths:
        abs_path = os.path.join(local_path, rel_path)
        if not os.path.isfile(abs_path):
            results.append({
                "path": rel_path,
                "error": "File not found",
            })
            continue

        try:
            with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            content = "".join(lines[:max_lines_per_file])
            truncated = len(lines) > max_lines_per_file

            ext = os.path.splitext(rel_path)[1].lower()
            from .repo_analyzer import EXTENSION_LANGUAGE_MAP
            language = EXTENSION_LANGUAGE_MAP.get(ext, "Unknown")

            results.append({
                "path": rel_path,
                "language": language,
                "total_lines": len(lines),
                "truncated": truncated,
                "content": content,
            })
        except Exception as e:
            results.append({
                "path": rel_path,
                "error": str(e),
            })

    return json.dumps(results, indent=2)


@mcp.tool()
def get_files_by_type(
    repo_path_or_url: str,
    file_type: str = "source",
    limit: int = 20,
) -> str:
    """Get files filtered by type from a previously analyzed repository.

    Args:
        repo_path_or_url: The same repo URL or path used in analyze_repository.
        file_type: One of: source, config, docs, test, build, other.
        limit: Maximum number of files to return (default 20).

    Returns:
        JSON list of files matching the type filter.
    """
    if repo_path_or_url not in _repo_cache:
        return json.dumps({"error": "Repository not analyzed yet. Call analyze_repository first."})

    repo = _repo_cache[repo_path_or_url]["repo"]

    try:
        ft = FileType(file_type)
    except ValueError:
        return json.dumps({"error": f"Invalid file_type. Must be one of: {[t.value for t in FileType]}"})

    matching = [
        {"path": f.path, "language": f.language, "lines": f.content.count("\n") + 1}
        for f in repo.files
        if f.file_type == ft
    ][:limit]

    return json.dumps(matching, indent=2)


@mcp.tool()
def get_directory_contents(
    repo_path_or_url: str,
    directory: str,
) -> str:
    """Get all files within a specific directory of the repository.

    Args:
        repo_path_or_url: The same repo URL or path used in analyze_repository.
        directory: Relative directory path (e.g. "src", "lib/utils").

    Returns:
        JSON with file paths, languages, and contents for all files in that directory.
    """
    if repo_path_or_url not in _repo_cache:
        return json.dumps({"error": "Repository not analyzed yet. Call analyze_repository first."})

    repo = _repo_cache[repo_path_or_url]["repo"]

    # Normalize directory path
    directory = directory.strip("/")

    matching_files = [
        f for f in repo.files
        if f.path.startswith(directory + "/") or (directory == "" and "/" not in f.path)
    ]

    results = []
    for f in matching_files:
        content = f.content
        if len(content) > 10000:
            content = content[:10000] + "\n... (truncated, use get_files_content for full content)"

        results.append({
            "path": f.path,
            "language": f.language,
            "type": f.file_type.value,
            "content": content,
        })

    return json.dumps(results, indent=2)


@mcp.tool()
def save_wiki_page(
    repo_name: str,
    page_name: str,
    content: str,
    output_dir: str | None = None,
) -> str:
    """Save a generated wiki page as a Markdown file.

    Call this to save each documentation page you generate.

    Args:
        repo_name: Name of the repository (used for the output folder).
        page_name: Filename for the page (e.g. "overview.md", "architecture.md").
            Without .md extension it will be added automatically.
        content: The Markdown content to save.
        output_dir: Optional custom output directory. Defaults to ~/.kod_dok/wikis/<repo_name>/

    Returns:
        JSON with the saved file path.
    """
    if not page_name.endswith(".md"):
        page_name += ".md"

    if output_dir is None:
        config = AppConfig.load()
        import re
        slug = re.sub(r"[^\w\s-]", "", repo_name.lower())
        slug = re.sub(r"[\s_]+", "-", slug).strip("-")
        output_dir = os.path.join(config.repo.output_dir, slug)

    os.makedirs(output_dir, exist_ok=True)
    filepath = os.path.join(output_dir, page_name)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)

    return json.dumps({
        "saved": True,
        "path": filepath,
        "size_bytes": len(content.encode("utf-8")),
    })


@mcp.tool()
def generate_wiki_index(
    repo_name: str,
    repo_url: str,
    pages: list[str],
    output_dir: str | None = None,
) -> str:
    """Generate and save a table-of-contents index page for the wiki.

    Call this after saving all wiki pages to create the index/landing page.

    Args:
        repo_name: Name of the repository.
        repo_url: URL of the repository (can be empty for local repos).
        pages: List of page filenames that were generated (e.g. ["overview.md", "architecture.md"]).
        output_dir: Optional custom output directory.

    Returns:
        JSON with the saved index file path.
    """
    from datetime import datetime, timezone

    lines = [
        f"# {repo_name} — Documentation Wiki\n",
        f"> Generated by KodDok on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n",
    ]
    if repo_url:
        lines.append(f"> Repository: {repo_url}\n")

    lines.append("\n## Table of Contents\n")
    for page in pages:
        display = page.replace(".md", "").replace("-", " ").replace("_", " ").title()
        lines.append(f"- [{display}]({page})")

    content = "\n".join(lines) + "\n"

    return save_wiki_page(repo_name, "index.md", content, output_dir)


# ── Entry point ──────────────────────────────────────────────────────────────

def run_mcp_server():
    """Start the MCP server with stdio transport."""
    mcp.run(transport="stdio")
