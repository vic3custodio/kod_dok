# KodDok

**AI-powered code documentation generator** — turn any GitHub/GitLab/Bitbucket repository into a comprehensive, structured wiki with architecture diagrams.

Inspired by [DeepWiki](https://github.com/AsyncFuncAI/deepwiki-open), built entirely in Python.

## ✨ Features

- **Instant Documentation** — Generate a full wiki from any repository URL or local path
- **Architecture Diagrams** — Automatic Mermaid diagrams for system architecture, data flow, and component relationships
- **Smart Analysis** — AI-powered understanding of code structure, patterns, and relationships
- **Ask Feature** — Chat with your repository to get context-aware answers about the code
- **Streaming Responses** — Real-time streaming via SSE for both wiki generation and Q&A
- **Web UI** — Beautiful dark-themed interface for generating and browsing wikis
- **CLI** — Full command-line interface for scripting and automation
- **Flexible LLM Backend** — Works with OpenAI, Azure OpenAI, Ollama, LM Studio, or any OpenAI-compatible API
- **Local Repo Support** — Document local repositories without cloning

## 🚀 Quick Start

### 1. Install

```bash
# Clone the repo
git clone https://github.com/your-user/kod_dok.git
cd kod_dok

# Install dependencies
pip install -e .
```

### 2a. Use with VS Code Copilot (Recommended — No API key needed!)

KodDok works as an **MCP server** that plugs directly into VS Code Copilot. Copilot's built-in model does all the AI work — no OpenAI key required.

**Setup:**

The MCP config is already created at `.vscode/mcp.json`. Just:

1. Open this project in VS Code
2. Make sure GitHub Copilot is installed and active
3. Open Copilot Chat (Agent mode) and the `kod_dok` MCP tools will be available

**Usage in Copilot Chat:**

```
@workspace Use kod_dok to generate documentation for /path/to/my/project
```

Or ask Copilot to use individual tools:
```
Use the analyze_repository tool on https://github.com/pallets/flask
```

**Available MCP Tools:**

| Tool | Description |
|---|---|
| `analyze_repository` | Scan repo structure, languages, file listing |
| `get_files_content` | Read specific source files |
| `get_files_by_type` | Filter files by type (source/config/test/docs) |
| `get_directory_contents` | Get all files in a directory |
| `save_wiki_page` | Save a generated wiki page to disk |
| `generate_wiki_index` | Create table-of-contents index page |

**To use with other MCP clients:**

```bash
kod_dok mcp  # starts MCP server on stdio
```

### 2b. Use Standalone (Requires OpenAI API Key)

```bash
# Copy the example env file
cp .env.example .env

# Edit .env with your API key
# At minimum, set OPENAI_API_KEY
```

#### Web UI

```bash
# Start the web server
kod_dok serve

# Open http://localhost:8000 in your browser
```

#### CLI

```bash
# Generate a wiki for a GitHub repo
kod_dok generate https://github.com/pallets/flask

# Generate for a local repo
kod_dok generate /path/to/your/project

# Analyze repo structure without generating docs
kod_dok analyze https://github.com/pallets/flask

# Ask a question about a repo
kod_dok ask https://github.com/pallets/flask "How does routing work?"
```

## 🏗️ Architecture

```
kod_dok/
├── kod_dok/
│   ├── __init__.py          # Package init
│   ├── __main__.py          # python -m kod_dok entrypoint
│   ├── cli.py               # Command-line interface
│   ├── config.py            # Configuration management
│   ├── models.py            # Data models
│   ├── repo_analyzer.py     # Repository cloning & analysis
│   ├── doc_generator.py     # LLM-powered documentation generation (standalone mode)
│   ├── wiki_builder.py      # Wiki orchestration & Markdown output (standalone mode)
│   ├── mcp_server.py        # MCP server for VS Code Copilot (no API key needed)
│   ├── server.py            # FastAPI web server (standalone mode)
│   └── templates/
│       └── index.html       # Web UI
├── .vscode/
│   └── mcp.json             # VS Code MCP configuration
├── pyproject.toml            # Python package config
├── requirements.txt          # Dependencies
├── .env.example              # Example environment config
└── README.md
```

### How It Works

1. **Clone & Analyze** — Clones the repository (shallow clone), walks the file tree, categorizes files by type/language, and builds a structural overview.

2. **Generate Overview** — Sends the repository structure and key file contents to the LLM to produce a comprehensive project overview.

3. **Generate Architecture** — Creates detailed architecture documentation with Mermaid diagrams showing system design, data flow, and component relationships.

4. **Generate Module Docs** — Documents individual files or groups of related files, covering purpose, key components, dependencies, and usage.

5. **Build Wiki** — Assembles all generated content into a structured Markdown wiki with table of contents and cross-linked pages.

6. **Ask (Q&A)** — Enables interactive questioning about the codebase using relevant file content as context.

## ⚙️ Configuration

### Environment Variables

| Variable | Description | Default |
|---|---|---|
| `OPENAI_API_KEY` | API key for the LLM provider | (required) |
| `OPENAI_BASE_URL` | Custom API endpoint | `https://api.openai.com/v1` |
| `KOD_DOK_MODEL` | LLM model to use | `gpt-4o-mini` |
| `KOD_DOK_TEMPERATURE` | Generation temperature (0-1) | `0.3` |
| `KOD_DOK_MAX_TOKENS` | Max tokens per response | `4096` |
| `KOD_DOK_CLONE_DIR` | Where to clone repositories | `~/.kod_dok/repos` |
| `KOD_DOK_OUTPUT_DIR` | Where to save generated wikis | `~/.kod_dok/wikis` |
| `KOD_DOK_HOST` | Server host | `0.0.0.0` |
| `KOD_DOK_PORT` | Server port | `8000` |
| `KOD_DOK_DEBUG` | Enable debug mode | `false` |

### Using with Different LLM Providers

#### OpenAI (default)
```env
OPENAI_API_KEY=sk-...
KOD_DOK_MODEL=gpt-4o-mini
```

#### Ollama (local)
```env
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_API_KEY=ollama
KOD_DOK_MODEL=llama3.1
```

#### Azure OpenAI
```env
OPENAI_BASE_URL=https://your-resource.openai.azure.com/openai/deployments/your-deployment
OPENAI_API_KEY=your-azure-key
KOD_DOK_MODEL=gpt-4o
```

#### LM Studio
```env
OPENAI_BASE_URL=http://localhost:1234/v1
OPENAI_API_KEY=lm-studio
KOD_DOK_MODEL=local-model
```

## 🔌 API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Web UI |
| `POST` | `/api/generate` | Start wiki generation (returns job ID) |
| `GET` | `/api/status/{job_id}` | Check generation progress |
| `GET` | `/api/wiki/{job_id}` | Get all generated wiki pages |
| `GET` | `/api/wiki/{job_id}/{page}` | Get a single wiki page |
| `POST` | `/api/generate/stream` | Stream overview generation (SSE) |
| `POST` | `/api/ask` | Ask a question about a repo |
| `POST` | `/api/ask/stream` | Stream answer about a repo (SSE) |
| `GET` | `/api/repos` | List analyzed repositories |

## 📄 License

MIT
