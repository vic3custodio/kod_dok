"""Data models for KodDok."""

from dataclasses import dataclass, field
from enum import Enum


class FileType(Enum):
    """Categorization of source files."""

    SOURCE = "source"
    CONFIG = "config"
    DOCS = "docs"
    TEST = "test"
    BUILD = "build"
    OTHER = "other"


@dataclass
class FileInfo:
    """Information about a single file in the repository."""

    path: str  # Relative path from repo root
    extension: str
    size_bytes: int
    content: str
    file_type: FileType
    language: str


@dataclass
class RepoStructure:
    """Analyzed repository structure."""

    name: str
    url: str
    local_path: str
    files: list[FileInfo] = field(default_factory=list)
    tree: str = ""  # ASCII tree representation
    languages: dict[str, int] = field(default_factory=dict)  # language -> file count
    total_files: int = 0
    total_lines: int = 0


@dataclass
class WikiSection:
    """A single section/page of the generated wiki."""

    title: str
    slug: str
    content: str  # Markdown content
    order: int = 0
    children: list["WikiSection"] = field(default_factory=list)


@dataclass
class Wiki:
    """Complete generated wiki for a repository."""

    repo_name: str
    repo_url: str
    overview: str = ""
    architecture: str = ""
    sections: list[WikiSection] = field(default_factory=list)
    mermaid_diagrams: list[str] = field(default_factory=list)


@dataclass
class GenerationProgress:
    """Progress tracking for wiki generation."""

    status: str = "idle"  # idle, cloning, analyzing, generating, complete, error
    current_step: str = ""
    total_steps: int = 0
    completed_steps: int = 0
    message: str = ""
    error: str = ""

    @property
    def percent(self) -> int:
        if self.total_steps == 0:
            return 0
        return int((self.completed_steps / self.total_steps) * 100)
