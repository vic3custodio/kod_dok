"""CLI entry point for KodDok."""

import argparse
import asyncio
import logging
import sys

from .config import AppConfig
from .models import GenerationProgress


def setup_logging(debug: bool = False):
    """Configure logging."""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def progress_printer(progress: GenerationProgress):
    """Print progress updates to console."""
    bar_width = 30
    filled = int(bar_width * progress.percent / 100)
    bar = "█" * filled + "░" * (bar_width - filled)
    status = f"\r  [{bar}] {progress.percent:3d}% | {progress.current_step}"
    if progress.message:
        status += f" — {progress.message}"
    sys.stdout.write(status.ljust(100))
    sys.stdout.flush()
    if progress.status in ("complete", "error"):
        print()


async def cmd_generate(args):
    """Generate wiki for a repository."""
    from .wiki_builder import build_wiki, save_wiki

    config = AppConfig.load()

    if args.model:
        config.llm.model = args.model
    if args.output:
        output_dir = args.output
    else:
        output_dir = None

    print(f"\n  🔍 KodDok — Generating documentation for: {args.repo}\n")

    wiki = await build_wiki(
        args.repo,
        config=config,
        progress_callback=progress_printer,
    )

    output = save_wiki(wiki, output_dir)
    print(f"\n  ✅ Wiki saved to: {output}\n")


async def cmd_analyze(args):
    """Analyze a repository structure without generating docs."""
    from .repo_analyzer import analyze_repo

    config = AppConfig.load()
    repo = analyze_repo(args.repo, config.repo)

    print(f"\n  📂 Repository: {repo.name}")
    print(f"  📁 Files: {repo.total_files}")
    print(f"  📝 Lines: {repo.total_lines:,}")
    print(f"\n  Languages:")
    for lang, count in repo.languages.items():
        print(f"    {lang}: {count} files")
    print(f"\n  Structure:")
    for line in repo.tree.split("\n")[:50]:
        print(f"    {line}")
    if repo.total_files > 50:
        print(f"    ... and {repo.total_files - 50} more files")
    print()


async def cmd_ask(args):
    """Ask a question about a repository."""
    from .repo_analyzer import analyze_repo
    from .doc_generator import ask_about_repo

    config = AppConfig.load()
    if args.model:
        config.llm.model = args.model

    print(f"\n  🔍 Analyzing {args.repo}...")
    repo = analyze_repo(args.repo, config.repo)

    print(f"  💬 Asking: {args.question}\n")
    answer = await ask_about_repo(args.question, repo, config.llm)
    print(answer)
    print()


def cmd_serve(args):
    """Start the web server."""
    import uvicorn

    config = AppConfig.load()
    host = args.host or config.host
    port = args.port or config.port

    print(f"\n  🚀 KodDok server starting at http://{host}:{port}\n")
    uvicorn.run(
        "kod_dok.server:app",
        host=host,
        port=port,
        reload=args.reload,
    )


def cmd_mcp(args):
    """Start the MCP server for VS Code Copilot."""
    from .mcp_server import run_mcp_server

    print("\n  🔌 KodDok MCP server starting (stdio transport)...\n", flush=True)
    run_mcp_server()


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="kod_dok",
        description="KodDok — AI-powered code documentation generator",
    )
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # generate command
    gen_parser = subparsers.add_parser("generate", help="Generate documentation wiki for a repository")
    gen_parser.add_argument("repo", help="Repository URL or local path")
    gen_parser.add_argument("-o", "--output", help="Output directory for the wiki")
    gen_parser.add_argument("-m", "--model", help="LLM model to use")

    # analyze command
    analyze_parser = subparsers.add_parser("analyze", help="Analyze repository structure")
    analyze_parser.add_argument("repo", help="Repository URL or local path")

    # ask command
    ask_parser = subparsers.add_parser("ask", help="Ask a question about a repository")
    ask_parser.add_argument("repo", help="Repository URL or local path")
    ask_parser.add_argument("question", help="The question to ask")
    ask_parser.add_argument("-m", "--model", help="LLM model to use")

    # serve command
    serve_parser = subparsers.add_parser("serve", help="Start the web server")
    serve_parser.add_argument("--host", default=None, help="Host to bind to")
    serve_parser.add_argument("--port", type=int, default=None, help="Port to listen on")
    serve_parser.add_argument("--reload", action="store_true", help="Enable auto-reload")

    # mcp command
    subparsers.add_parser("mcp", help="Start as MCP server for VS Code Copilot (no API key needed)")

    args = parser.parse_args()
    setup_logging(args.debug)

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    if args.command == "serve":
        cmd_serve(args)
    elif args.command == "mcp":
        cmd_mcp(args)
    elif args.command == "generate":
        asyncio.run(cmd_generate(args))
    elif args.command == "analyze":
        asyncio.run(cmd_analyze(args))
    elif args.command == "ask":
        asyncio.run(cmd_ask(args))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
