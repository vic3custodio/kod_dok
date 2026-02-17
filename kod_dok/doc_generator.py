"""LLM-powered documentation generation using OpenAI-compatible APIs."""

import json
import logging
from collections.abc import AsyncIterator

from openai import AsyncOpenAI

from .config import LLMConfig
from .models import FileInfo, FileType, RepoStructure

logger = logging.getLogger(__name__)


def _get_client(config: LLMConfig) -> AsyncOpenAI:
    """Create an async OpenAI client."""
    return AsyncOpenAI(
        api_key=config.api_key,
        base_url=config.base_url,
    )


# ── Prompts ──────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert technical writer and software architect.
You generate clear, comprehensive, well-structured documentation for code repositories.
Your documentation should be in Markdown format.
When describing architecture, include Mermaid diagrams where appropriate using ```mermaid code blocks.
Be concise but thorough. Focus on what the code does, how components relate, and why design decisions were made.
Do not reproduce entire source files — summarize and explain."""

OVERVIEW_PROMPT = """Analyze this repository and generate a comprehensive overview document.

Repository: {repo_name}
URL: {repo_url}

File Structure:
```
{tree}
```

Languages used: {languages}
Total files: {total_files} | Total lines: {total_lines}

Here are the key files in the repository (showing the most important ones):

{file_summaries}

Generate the following sections in Markdown:
1. **Project Overview** — What is this project? What problem does it solve?
2. **Tech Stack** — Languages, frameworks, and key libraries used.
3. **Architecture Overview** — High-level architecture with a Mermaid diagram.
4. **Project Structure** — Explain the directory layout and what each major directory/file does.
5. **Getting Started** — How to set up and run the project (infer from config files).
6. **Key Design Decisions** — Notable patterns, conventions, or architectural choices.

Be specific to THIS repository. Don't make up features that aren't in the code."""

MODULE_DOC_PROMPT = """Document the following module/file from the repository "{repo_name}".

File: `{file_path}`
Language: {language}
Type: {file_type}

```{lang_hint}
{content}
```

Generate concise documentation covering:
1. **Purpose** — What this file/module does (1-2 sentences).
2. **Key Components** — Classes, functions, or exports with brief descriptions.
3. **Dependencies** — What it imports/requires.
4. **Usage** — How it's used in the broader project.

Keep it concise. Use bullet points. Don't reproduce the full source code."""

ARCHITECTURE_PROMPT = """Based on the following repository structure and file contents, generate a
detailed architecture document with Mermaid diagrams.

Repository: {repo_name}

File Structure:
```
{tree}
```

Key files and their purposes:
{file_summaries}

Generate:
1. **System Architecture** — Overall system design with a Mermaid flowchart or block diagram.
2. **Data Flow** — How data moves through the system (with Mermaid sequence or flowchart diagram).
3. **Component Relationships** — How modules/packages depend on each other (with Mermaid diagram).
4. **Key Patterns** — Design patterns used in the codebase.

Use ```mermaid code blocks for all diagrams. Make diagrams detailed but readable."""

GROUP_DOC_PROMPT = """Document the following group of related files from the repository "{repo_name}".
This group is categorized as: **{group_name}**

Files in this group:
{file_list}

Here are the file contents:

{file_contents}

Generate a single cohesive document that:
1. **Overview** — What this group of files does together (2-3 sentences).
2. **Components** — Key classes, functions, or modules with descriptions.
3. **Relationships** — How these files work together.
4. **Important Details** — Notable patterns, configurations, or behaviors.

Be concise and focus on the most important aspects."""


# ── Generation Functions ─────────────────────────────────────────────────────

async def _generate(
    client: AsyncOpenAI,
    config: LLMConfig,
    system: str,
    user: str,
) -> str:
    """Make a single LLM completion call."""
    response = await client.chat.completions.create(
        model=config.model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )
    return response.choices[0].message.content or ""


async def _generate_stream(
    client: AsyncOpenAI,
    config: LLMConfig,
    system: str,
    user: str,
) -> AsyncIterator[str]:
    """Stream a completion response."""
    stream = await client.chat.completions.create(
        model=config.model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        stream=True,
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta


def _build_file_summaries(files: list[FileInfo], max_chars: int = 80000) -> str:
    """Build a compact summary of files for context."""
    summaries = []
    total_chars = 0

    # Prioritize source files, then config, then docs
    priority = {FileType.SOURCE: 0, FileType.CONFIG: 1, FileType.DOCS: 2, FileType.TEST: 3}
    sorted_files = sorted(files, key=lambda f: (priority.get(f.file_type, 9), f.path))

    for f in sorted_files:
        # Truncate large files
        content = f.content
        if len(content) > 3000:
            content = content[:3000] + "\n... (truncated)"

        entry = f"### `{f.path}` ({f.language}, {f.file_type.value})\n```\n{content}\n```\n"

        if total_chars + len(entry) > max_chars:
            summaries.append(
                f"\n... and {len(sorted_files) - len(summaries)} more files (truncated for context limit)"
            )
            break

        summaries.append(entry)
        total_chars += len(entry)

    return "\n".join(summaries)


def _group_files(files: list[FileInfo]) -> dict[str, list[FileInfo]]:
    """Group files by their top-level directory or category."""
    groups: dict[str, list[FileInfo]] = {}

    for f in files:
        parts = f.path.split("/")
        if len(parts) > 1:
            group = parts[0]
        else:
            group = "_root"

        groups.setdefault(group, []).append(f)

    return groups


async def generate_overview(
    repo: RepoStructure,
    config: LLMConfig,
) -> str:
    """Generate a comprehensive project overview."""
    client = _get_client(config)

    languages_str = ", ".join(f"{lang} ({count} files)" for lang, count in repo.languages.items())
    file_summaries = _build_file_summaries(repo.files)

    prompt = OVERVIEW_PROMPT.format(
        repo_name=repo.name,
        repo_url=repo.url or "(local repository)",
        tree=repo.tree,
        languages=languages_str or "N/A",
        total_files=repo.total_files,
        total_lines=repo.total_lines,
        file_summaries=file_summaries,
    )

    logger.info("Generating project overview for %s...", repo.name)
    return await _generate(client, config, SYSTEM_PROMPT, prompt)


async def generate_overview_stream(
    repo: RepoStructure,
    config: LLMConfig,
) -> AsyncIterator[str]:
    """Stream a comprehensive project overview."""
    client = _get_client(config)

    languages_str = ", ".join(f"{lang} ({count} files)" for lang, count in repo.languages.items())
    file_summaries = _build_file_summaries(repo.files)

    prompt = OVERVIEW_PROMPT.format(
        repo_name=repo.name,
        repo_url=repo.url or "(local repository)",
        tree=repo.tree,
        languages=languages_str or "N/A",
        total_files=repo.total_files,
        total_lines=repo.total_lines,
        file_summaries=file_summaries,
    )

    async for chunk in _generate_stream(client, config, SYSTEM_PROMPT, prompt):
        yield chunk


async def generate_architecture(
    repo: RepoStructure,
    config: LLMConfig,
) -> str:
    """Generate architecture documentation with Mermaid diagrams."""
    client = _get_client(config)

    file_summaries = _build_file_summaries(
        [f for f in repo.files if f.file_type == FileType.SOURCE],
        max_chars=60000,
    )

    prompt = ARCHITECTURE_PROMPT.format(
        repo_name=repo.name,
        tree=repo.tree,
        file_summaries=file_summaries,
    )

    logger.info("Generating architecture docs for %s...", repo.name)
    return await _generate(client, config, SYSTEM_PROMPT, prompt)


async def generate_module_doc(
    file: FileInfo,
    repo_name: str,
    config: LLMConfig,
) -> str:
    """Generate documentation for a single file/module."""
    client = _get_client(config)

    # Detect language hint for code blocks
    lang_hints = {
        "Python": "python", "JavaScript": "javascript", "TypeScript": "typescript",
        "Java": "java", "Go": "go", "Rust": "rust", "Ruby": "ruby",
        "PHP": "php", "C": "c", "C++": "cpp", "C#": "csharp",
        "Swift": "swift", "Kotlin": "kotlin", "Scala": "scala",
        "HTML": "html", "CSS": "css", "SQL": "sql", "Shell": "bash",
        "YAML": "yaml", "JSON": "json", "TOML": "toml",
    }
    lang_hint = lang_hints.get(file.language, "")

    content = file.content
    if len(content) > 8000:
        content = content[:8000] + "\n... (truncated)"

    prompt = MODULE_DOC_PROMPT.format(
        repo_name=repo_name,
        file_path=file.path,
        language=file.language,
        file_type=file.file_type.value,
        lang_hint=lang_hint,
        content=content,
    )

    return await _generate(client, config, SYSTEM_PROMPT, prompt)


async def generate_group_doc(
    group_name: str,
    files: list[FileInfo],
    repo_name: str,
    config: LLMConfig,
) -> str:
    """Generate documentation for a group of related files."""
    client = _get_client(config)

    file_list = "\n".join(f"- `{f.path}` ({f.language})" for f in files)

    # Build file contents with truncation
    contents = []
    total = 0
    for f in files:
        content = f.content
        if len(content) > 4000:
            content = content[:4000] + "\n... (truncated)"
        entry = f"#### `{f.path}`\n```\n{content}\n```\n"
        if total + len(entry) > 50000:
            contents.append(f"... and {len(files) - len(contents)} more files")
            break
        contents.append(entry)
        total += len(entry)

    prompt = GROUP_DOC_PROMPT.format(
        repo_name=repo_name,
        group_name=group_name,
        file_list=file_list,
        file_contents="\n".join(contents),
    )

    return await _generate(client, config, SYSTEM_PROMPT, prompt)


async def ask_about_repo(
    question: str,
    repo: RepoStructure,
    config: LLMConfig,
    history: list[dict] | None = None,
) -> str:
    """Answer a question about the repository using RAG-like context."""
    client = _get_client(config)

    # Build context from relevant files (simple keyword matching for now)
    question_lower = question.lower()
    relevant_files = []

    for f in repo.files:
        # Simple relevance: check if any word from the question appears in the file path or content
        if any(
            word in f.path.lower() or word in f.content[:500].lower()
            for word in question_lower.split()
            if len(word) > 3
        ):
            relevant_files.append(f)

    # If nothing matched, include the most important files
    if not relevant_files:
        relevant_files = [
            f for f in repo.files
            if f.file_type == FileType.SOURCE
        ][:10]

    context = _build_file_summaries(relevant_files, max_chars=40000)

    system = f"""You are a helpful assistant that answers questions about the code repository "{repo.name}".
You have access to the repository's source code as context.
Answer based on the actual code. If you're not sure, say so.
Use Markdown formatting. Include code snippets when helpful."""

    messages = [{"role": "system", "content": system}]

    # Add conversation history
    if history:
        messages.extend(history)

    user_msg = f"""Context (relevant source files):
{context}

Repository structure:
```
{repo.tree}
```

Question: {question}"""

    messages.append({"role": "user", "content": user_msg})

    response = await client.chat.completions.create(
        model=config.model,
        messages=messages,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )
    return response.choices[0].message.content or ""


async def ask_about_repo_stream(
    question: str,
    repo: RepoStructure,
    config: LLMConfig,
    history: list[dict] | None = None,
) -> AsyncIterator[str]:
    """Stream answer to a question about the repository."""
    client = _get_client(config)

    question_lower = question.lower()
    relevant_files = []

    for f in repo.files:
        if any(
            word in f.path.lower() or word in f.content[:500].lower()
            for word in question_lower.split()
            if len(word) > 3
        ):
            relevant_files.append(f)

    if not relevant_files:
        relevant_files = [
            f for f in repo.files
            if f.file_type == FileType.SOURCE
        ][:10]

    context = _build_file_summaries(relevant_files, max_chars=40000)

    system = f"""You are a helpful assistant that answers questions about the code repository "{repo.name}".
You have access to the repository's source code as context.
Answer based on the actual code. If you're not sure, say so.
Use Markdown formatting. Include code snippets when helpful."""

    messages = [{"role": "system", "content": system}]

    if history:
        messages.extend(history)

    user_msg = f"""Context (relevant source files):
{context}

Repository structure:
```
{repo.tree}
```

Question: {question}"""

    messages.append({"role": "user", "content": user_msg})

    stream = await client.chat.completions.create(
        model=config.model,
        messages=messages,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        stream=True,
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta
