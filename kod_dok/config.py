"""Configuration management for KodDok."""

import os
from pathlib import Path
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class LLMConfig:
    """LLM provider configuration."""

    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    temperature: float = 0.3
    max_tokens: int = 4096

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("KOD_DOK_MODEL", "gpt-4o-mini"),
            temperature=float(os.getenv("KOD_DOK_TEMPERATURE", "0.3")),
            max_tokens=int(os.getenv("KOD_DOK_MAX_TOKENS", "4096")),
        )


@dataclass
class RepoConfig:
    """Repository handling configuration."""

    clone_dir: str = field(default_factory=lambda: os.getenv(
        "KOD_DOK_CLONE_DIR",
        str(Path.home() / ".kod_dok" / "repos"),
    ))
    output_dir: str = field(default_factory=lambda: os.getenv(
        "KOD_DOK_OUTPUT_DIR",
        str(Path.home() / ".kod_dok" / "wikis"),
    ))
    max_file_size_kb: int = 500
    max_files: int = 500

    # File extensions to include for documentation
    include_extensions: list[str] = field(default_factory=lambda: [
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".rb",
        ".php", ".c", ".cpp", ".h", ".hpp", ".cs", ".swift", ".kt", ".scala",
        ".vue", ".svelte", ".html", ".css", ".scss", ".sql", ".sh", ".bash",
        ".yaml", ".yml", ".toml", ".json", ".md", ".txt", ".cfg", ".ini",
        ".dockerfile", ".makefile", ".cmake",
    ])

    # Directories to always skip
    exclude_dirs: list[str] = field(default_factory=lambda: [
        ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
        ".env", "dist", "build", ".next", ".nuxt", "target", "bin", "obj",
        ".idea", ".vscode", ".gradle", ".mvn", "vendor", "Pods",
        ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
        "htmlcov", "coverage", ".eggs", "*.egg-info",
    ])

    # Files to always skip
    exclude_files: list[str] = field(default_factory=lambda: [
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
        "Pipfile.lock", "composer.lock", "Gemfile.lock", "Cargo.lock",
        "go.sum", ".DS_Store", "thumbs.db",
    ])


@dataclass
class AppConfig:
    """Main application configuration."""

    llm: LLMConfig = field(default_factory=LLMConfig.from_env)
    repo: RepoConfig = field(default_factory=RepoConfig)
    host: str = field(default_factory=lambda: os.getenv("KOD_DOK_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.getenv("KOD_DOK_PORT", "8000")))
    debug: bool = field(default_factory=lambda: os.getenv("KOD_DOK_DEBUG", "false").lower() == "true")

    @classmethod
    def load(cls) -> "AppConfig":
        return cls()
