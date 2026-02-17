"""Wiki builder — orchestrates doc generation and outputs structured Markdown wiki."""

import asyncio
import logging
import os
import re
from pathlib import Path
from datetime import datetime, timezone

from .config import AppConfig, LLMConfig, RepoConfig
from .models import FileInfo, FileType, GenerationProgress, RepoStructure, Wiki, WikiSection
from .repo_analyzer import analyze_repo
from .doc_generator import (
    generate_architecture,
    generate_group_doc,
    generate_module_doc,
    generate_overview,
)

logger = logging.getLogger(__name__)


def _slugify(text: str) -> str:
    """Convert text to a URL/filename-friendly slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug.strip("-")


def _group_source_files(files: list[FileInfo]) -> dict[str, list[FileInfo]]:
    """Group source files by top-level directory."""
    groups: dict[str, list[FileInfo]] = {}

    for f in files:
        if f.file_type not in (FileType.SOURCE, FileType.CONFIG):
            continue

        parts = f.path.split("/")
        if len(parts) > 1:
            group = parts[0]
        else:
            group = "_root"

        groups.setdefault(group, []).append(f)

    return groups


async def build_wiki(
    repo_path_or_url: str,
    config: AppConfig | None = None,
    progress_callback=None,
) -> Wiki:
    """Build a complete wiki for a repository.

    Args:
        repo_path_or_url: GitHub URL or local path to a repository.
        config: Application configuration.
        progress_callback: Optional callable(GenerationProgress) for status updates.

    Returns:
        A fully generated Wiki object.
    """
    if config is None:
        config = AppConfig.load()

    progress = GenerationProgress(status="cloning", current_step="Cloning/loading repository")

    def _update(status: str, step: str, completed: int = 0, total: int = 0, msg: str = ""):
        progress.status = status
        progress.current_step = step
        progress.completed_steps = completed
        progress.total_steps = total
        progress.message = msg
        if progress_callback:
            progress_callback(progress)

    # Step 1: Analyze the repository
    _update("analyzing", "Analyzing repository structure", 0, 5)
    repo = analyze_repo(repo_path_or_url, config.repo)
    _update("analyzing", "Repository analyzed", 1, 5, f"Found {repo.total_files} files")

    if not repo.files:
        _update("error", "No files found", error="No analyzable files found in the repository")
        return Wiki(repo_name=repo.name, repo_url=repo.url)

    wiki = Wiki(repo_name=repo.name, repo_url=repo.url)

    # Step 2: Generate overview
    _update("generating", "Generating project overview", 1, 5)
    try:
        wiki.overview = await generate_overview(repo, config.llm)
    except Exception as e:
        logger.error("Failed to generate overview: %s", e)
        wiki.overview = f"# {repo.name}\n\n*Overview generation failed: {e}*"
    _update("generating", "Overview generated", 2, 5)

    # Step 3: Generate architecture
    _update("generating", "Generating architecture documentation", 2, 5)
    try:
        wiki.architecture = await generate_architecture(repo, config.llm)
    except Exception as e:
        logger.error("Failed to generate architecture: %s", e)
        wiki.architecture = "*Architecture generation failed.*"
    _update("generating", "Architecture generated", 3, 5)

    # Step 4: Generate module/group documentation
    _update("generating", "Generating module documentation", 3, 5)
    groups = _group_source_files(repo.files)

    sections: list[WikiSection] = []
    order = 0

    # Generate docs for each group
    for group_name, group_files in groups.items():
        display_name = group_name if group_name != "_root" else "Root Files"

        if len(group_files) <= 3:
            # Document individual files
            children = []
            for f in group_files:
                try:
                    content = await generate_module_doc(f, repo.name, config.llm)
                except Exception as e:
                    logger.error("Failed to document %s: %s", f.path, e)
                    content = f"# `{f.path}`\n\n*Documentation generation failed.*"

                children.append(WikiSection(
                    title=f.path,
                    slug=_slugify(f.path),
                    content=content,
                    order=order,
                ))
                order += 1

            sections.append(WikiSection(
                title=display_name,
                slug=_slugify(display_name),
                content=f"# {display_name}\n\nThis section covers the files in `{group_name}/`.",
                order=order,
                children=children,
            ))
        else:
            # Document the group as a whole
            try:
                content = await generate_group_doc(display_name, group_files, repo.name, config.llm)
            except Exception as e:
                logger.error("Failed to document group %s: %s", display_name, e)
                content = f"# {display_name}\n\n*Documentation generation failed.*"

            sections.append(WikiSection(
                title=display_name,
                slug=_slugify(display_name),
                content=content,
                order=order,
            ))
        order += 1

    wiki.sections = sections
    _update("generating", "Module documentation generated", 4, 5)

    # Step 5: Extract Mermaid diagrams from all content
    all_content = wiki.overview + "\n" + wiki.architecture
    for s in wiki.sections:
        all_content += "\n" + s.content
        for child in s.children:
            all_content += "\n" + child.content

    mermaid_pattern = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
    wiki.mermaid_diagrams = mermaid_pattern.findall(all_content)

    _update("complete", "Wiki generation complete", 5, 5, "Done!")
    return wiki


def wiki_to_markdown(wiki: Wiki) -> dict[str, str]:
    """Convert a Wiki object to a dict of filename → Markdown content."""
    pages: dict[str, str] = {}

    # Index / table of contents
    toc_lines = [
        f"# {wiki.repo_name} — Documentation Wiki\n",
        f"> Generated by [KodDok](https://github.com/kod-dok) on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n",
    ]
    if wiki.repo_url:
        toc_lines.append(f"> Repository: {wiki.repo_url}\n")

    toc_lines.append("\n## Table of Contents\n")
    toc_lines.append("- [Overview](overview.md)")
    toc_lines.append("- [Architecture](architecture.md)")

    for section in wiki.sections:
        fname = f"{section.slug}.md"
        toc_lines.append(f"- [{section.title}]({fname})")
        for child in section.children:
            child_fname = f"{child.slug}.md"
            toc_lines.append(f"  - [{child.title}]({child_fname})")

    pages["index.md"] = "\n".join(toc_lines) + "\n"

    # Overview
    pages["overview.md"] = wiki.overview

    # Architecture
    pages["architecture.md"] = wiki.architecture

    # Sections
    for section in wiki.sections:
        if section.children:
            # Section index page
            child_links = "\n".join(
                f"- [{c.title}]({c.slug}.md)" for c in section.children
            )
            pages[f"{section.slug}.md"] = f"{section.content}\n\n## Files\n\n{child_links}\n"

            # Child pages
            for child in section.children:
                pages[f"{child.slug}.md"] = child.content
        else:
            pages[f"{section.slug}.md"] = section.content

    return pages


def save_wiki(wiki: Wiki, output_dir: str | None = None) -> str:
    """Save a wiki to disk as Markdown files.

    Returns the output directory path.
    """
    if output_dir is None:
        config = AppConfig.load()
        output_dir = os.path.join(config.repo.output_dir, _slugify(wiki.repo_name))

    os.makedirs(output_dir, exist_ok=True)

    pages = wiki_to_markdown(wiki)
    for filename, content in pages.items():
        filepath = os.path.join(output_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        logger.info("Saved %s", filepath)

    logger.info("Wiki saved to %s (%d pages)", output_dir, len(pages))
    return output_dir
