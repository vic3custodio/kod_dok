"""FastAPI web server for KodDok."""

import asyncio
import json
import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import AppConfig
from .models import GenerationProgress, RepoStructure
from .repo_analyzer import analyze_repo
from .doc_generator import (
    ask_about_repo_stream,
    generate_overview_stream,
)
from .wiki_builder import build_wiki, save_wiki, wiki_to_markdown

logger = logging.getLogger(__name__)

app = FastAPI(
    title="KodDok",
    description="AI-powered code documentation generator",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory state ──────────────────────────────────────────────────────────

# Active generation jobs
_jobs: dict[str, GenerationProgress] = {}
# Cached repo structures (for "Ask" feature)
_repos: dict[str, RepoStructure] = {}
# Cached wiki markdowns
_wikis: dict[str, dict[str, str]] = {}

config = AppConfig.load()


# ── Request/Response Models ──────────────────────────────────────────────────

class GenerateRequest(BaseModel):
    repo_url: str
    model: str | None = None
    temperature: float | None = None


class AskRequest(BaseModel):
    repo_url: str
    question: str
    history: list[dict] | None = None


# ── Template serving ─────────────────────────────────────────────────────────

TEMPLATE_DIR = Path(__file__).parent / "templates"


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the main HTML page."""
    template_path = TEMPLATE_DIR / "index.html"
    if not template_path.exists():
        return HTMLResponse("<h1>KodDok</h1><p>Template not found.</p>", status_code=500)
    return HTMLResponse(template_path.read_text(encoding="utf-8"))


# ── API Endpoints ────────────────────────────────────────────────────────────

@app.post("/api/generate")
async def generate_wiki_endpoint(req: GenerateRequest):
    """Start wiki generation for a repository. Returns a job ID."""
    job_id = str(uuid.uuid4())[:8]

    # Override model settings if provided
    gen_config = AppConfig.load()
    if req.model:
        gen_config.llm.model = req.model
    if req.temperature is not None:
        gen_config.llm.temperature = req.temperature

    progress = GenerationProgress(status="queued", current_step="Queued")
    _jobs[job_id] = progress

    async def _run():
        try:
            def _cb(p: GenerationProgress):
                _jobs[job_id] = GenerationProgress(
                    status=p.status,
                    current_step=p.current_step,
                    total_steps=p.total_steps,
                    completed_steps=p.completed_steps,
                    message=p.message,
                    error=p.error,
                )

            wiki = await build_wiki(req.repo_url, gen_config, progress_callback=_cb)

            # Cache results
            pages = wiki_to_markdown(wiki)
            _wikis[job_id] = pages

            # Also cache repo structure for "Ask" feature
            repo = analyze_repo(req.repo_url, gen_config.repo)
            _repos[req.repo_url] = repo

            # Save to disk
            output_dir = save_wiki(wiki)
            _jobs[job_id].message = f"Saved to {output_dir}"
            _jobs[job_id].status = "complete"

        except Exception as e:
            logger.exception("Wiki generation failed")
            _jobs[job_id].status = "error"
            _jobs[job_id].error = str(e)

    asyncio.create_task(_run())
    return {"job_id": job_id}


@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    """Get the status of a generation job."""
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")
    p = _jobs[job_id]
    return {
        "job_id": job_id,
        "status": p.status,
        "current_step": p.current_step,
        "percent": p.percent,
        "message": p.message,
        "error": p.error,
    }


@app.get("/api/wiki/{job_id}")
async def get_wiki(job_id: str):
    """Get the generated wiki pages."""
    if job_id not in _wikis:
        raise HTTPException(404, "Wiki not found. Generate it first.")
    return {"pages": _wikis[job_id]}


@app.get("/api/wiki/{job_id}/{page}")
async def get_wiki_page(job_id: str, page: str):
    """Get a single wiki page."""
    if job_id not in _wikis:
        raise HTTPException(404, "Wiki not found")
    if page not in _wikis[job_id]:
        raise HTTPException(404, f"Page '{page}' not found")
    return {"page": page, "content": _wikis[job_id][page]}


@app.post("/api/generate/stream")
async def generate_wiki_stream(req: GenerateRequest):
    """Stream the overview generation for a repository (SSE)."""
    gen_config = AppConfig.load()
    if req.model:
        gen_config.llm.model = req.model
    if req.temperature is not None:
        gen_config.llm.temperature = req.temperature

    # Analyze repo first
    try:
        repo = analyze_repo(req.repo_url, gen_config.repo)
        _repos[req.repo_url] = repo
    except Exception as e:
        raise HTTPException(400, f"Failed to analyze repository: {e}")

    async def event_stream():
        try:
            async for chunk in generate_overview_stream(repo, gen_config.llm):
                data = json.dumps({"type": "content", "data": chunk})
                yield f"data: {data}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'data': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/ask/stream")
async def ask_stream(req: AskRequest):
    """Stream an answer about a repository (SSE)."""
    gen_config = AppConfig.load()

    # Get or build repo structure
    if req.repo_url in _repos:
        repo = _repos[req.repo_url]
    else:
        try:
            repo = analyze_repo(req.repo_url, gen_config.repo)
            _repos[req.repo_url] = repo
        except Exception as e:
            raise HTTPException(400, f"Failed to analyze repository: {e}")

    async def event_stream():
        try:
            async for chunk in ask_about_repo_stream(
                req.question, repo, gen_config.llm, req.history
            ):
                data = json.dumps({"type": "content", "data": chunk})
                yield f"data: {data}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'data': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/ask")
async def ask_endpoint(req: AskRequest):
    """Answer a question about a repository (non-streaming)."""
    from .doc_generator import ask_about_repo

    gen_config = AppConfig.load()

    if req.repo_url in _repos:
        repo = _repos[req.repo_url]
    else:
        try:
            repo = analyze_repo(req.repo_url, gen_config.repo)
            _repos[req.repo_url] = repo
        except Exception as e:
            raise HTTPException(400, f"Failed to analyze repository: {e}")

    try:
        answer = await ask_about_repo(req.question, repo, gen_config.llm, req.history)
        return {"answer": answer}
    except Exception as e:
        raise HTTPException(500, f"Failed to generate answer: {e}")


@app.get("/api/repos")
async def list_repos():
    """List cached/analyzed repositories."""
    return {
        "repos": [
            {"url": url, "name": repo.name, "files": repo.total_files, "lines": repo.total_lines}
            for url, repo in _repos.items()
        ]
    }
