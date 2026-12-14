"""FastAPI app: REST + Server-Sent Events over the compiled LangGraph.

Run (dev):  cd backend && uvicorn api.main:app --reload --port 8000
In production the same app also serves the built React app from
``frontend/dist``, so everything deploys as one service.

The API wraps the graph; it never re-implements graph logic. All request
bodies are validated with Pydantic and errors come back as clear 4xx JSON.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from sse_starlette.sse import EventSourceResponse

from api.events import LABELS
from api.runs import RunConflict, RunManager, RunNotFound
from scout import config, llm
from scout.pdf import render_pdf
from scout.schemas import MarketBrief
from scout.tools.adzuna import AdzunaAuthError, credentials

FRONTEND_DIST = Path(
    os.getenv("SCOUT_FRONTEND_DIST") or config.PROJECT_ROOT.parent / "frontend" / "dist"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runs = await RunManager.create(config.STATE_DIR)
    yield
    await app.state.runs.close()


app = FastAPI(title="Talent Market Scout API", lifespan=lifespan)
# Compresses the built JS/CSS; Starlette skips text/event-stream, so SSE stays live.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    # Vite dev server, plus any separately hosted frontend (e.g. the Vercel deploy):
    # CORS_ORIGINS="https://scout.vercel.app,https://other.example".
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"]
    + [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


def manager(request: Request) -> RunManager:
    return request.app.state.runs


# --------------------------------------------------------------------------- bodies
class RunCreate(BaseModel):
    request: str = Field(min_length=3, max_length=300, description="e.g. 'Data Analyst, Bangalore'")
    seniority: Literal["intern", "junior", "mid", "senior", "lead"] | None = None
    work_mode: Literal["remote", "hybrid", "on-site"] | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    plan_approval: bool = False
    user_id: str = Field(default="default", max_length=64, pattern=r"^[\w.-]+$")

    def raw_text(self) -> str:
        extras = [f"{k}: {v}" for k, v in (("seniority", self.seniority),
                  ("work mode", self.work_mode), ("currency", self.currency)) if v]  # fmt: skip
        return self.request.strip() + (f" ({'; '.join(extras)})" if extras else "")


class ResumeBody(BaseModel):
    answers: list[str] | None = Field(default=None, max_length=3)
    approve: bool | None = None
    plan: dict | None = None


def config_problems() -> dict[str, str | None]:
    out: dict[str, str | None] = {"llm": None, "adzuna": None}
    try:
        llm.check_llm_config()
    except llm.LLMConfigError as exc:
        out["llm"] = str(exc)
    try:
        credentials()
    except AdzunaAuthError as exc:
        out["adzuna"] = str(exc)
    return out


# --------------------------------------------------------------------------- routes
@app.get("/api/graph")
async def graph_json(request: Request):
    """The compiled LangGraph, as nodes and edges, for the UI's graph map.

    Read from ``graph.get_graph()`` at request time, so the map can never drift from
    the code: conditional edges (routing decisions) are flagged as such.
    """
    g = manager(request).graph.get_graph()
    nodes = [{"id": n.id, "label": LABELS.get(n.id, n.id.strip("_"))} for n in g.nodes.values()]
    edges = [
        {"source": e.source, "target": e.target, "conditional": bool(e.conditional),
         "label": e.data if isinstance(e.data, str) else None}
        for e in g.edges
    ]  # fmt: skip
    return {"nodes": nodes, "edges": edges}


@app.get("/api/health")
async def health():
    problems = config_problems()
    return {
        "ok": not any(problems.values()),
        "llm_configured": problems["llm"] is None,
        "adzuna_configured": problems["adzuna"] is None,
        "model": llm.model_label(),
        "problems": [p for p in problems.values() if p],
    }


@app.post("/api/runs", status_code=201)
async def create_run(body: RunCreate, request: Request):
    problems = [p for p in config_problems().values() if p]
    if problems:
        raise HTTPException(
            503, detail={"message": "The server is not configured.", "problems": problems}
        )
    thread_id = await manager(request).start(body.raw_text(), body.user_id, body.plan_approval)
    return {"thread_id": thread_id}


@app.get("/api/runs/{thread_id}")
async def get_run(thread_id: str, request: Request):
    try:
        return await manager(request).snapshot(thread_id)
    except RunNotFound:
        raise HTTPException(404, detail="Run not found.") from None


@app.get("/api/runs/{thread_id}/events")
async def run_events(
    thread_id: str, request: Request, last_event_id: str | None = Header(default=None)
):
    mgr = manager(request)
    try:
        await mgr.snapshot(thread_id)
    except RunNotFound:
        raise HTTPException(404, detail="Run not found.") from None
    after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    after = int(request.query_params.get("after", after))

    async def stream():
        async for event in mgr.subscribe(thread_id, after):
            yield {"id": str(event["id"]), "data": json.dumps(event, default=str)}

    return EventSourceResponse(stream(), ping=10)


@app.post("/api/runs/{thread_id}/resume")
async def resume_run(thread_id: str, body: ResumeBody, request: Request):
    try:
        await manager(request).resume(
            thread_id, answers=body.answers, approve=body.approve, plan=body.plan
        )
    except RunNotFound:
        raise HTTPException(404, detail="Run not found.") from None
    except RunConflict as exc:
        raise HTTPException(409, detail=str(exc)) from None
    except ValidationError as exc:
        raise HTTPException(422, detail=json.loads(exc.json(include_url=False))) from None
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    return {"ok": True}


@app.post("/api/runs/{thread_id}/retry")
async def retry_run(thread_id: str, request: Request):
    try:
        await manager(request).retry(thread_id)
    except RunNotFound:
        raise HTTPException(404, detail="Run not found.") from None
    except RunConflict as exc:
        raise HTTPException(409, detail=str(exc)) from None
    return {"ok": True}


DOWNLOADS = {"json": ("brief.json", "application/json"), "md": ("brief.md", "text/markdown"),
             "csv": ("postings.csv", "text/csv"),
             # Built on request from brief.json, so every saved brief can be downloaded as PDF.
             "pdf": ("brief.json", "application/pdf")}  # fmt: skip


@app.get("/api/runs/{thread_id}/brief.{ext}")
async def download(thread_id: str, ext: str, request: Request):
    if ext not in DOWNLOADS:
        raise HTTPException(404, detail="Unknown format.")
    mgr = manager(request)
    try:
        values = await mgr.state_values(thread_id)
    except RunNotFound:
        raise HTTPException(404, detail="Run not found.") from None
    folder = mgr.output_dir(values)
    name, mime = DOWNLOADS[ext]
    if not folder or not (folder / name).exists():
        raise HTTPException(404, detail="The brief is not ready yet.")
    if ext == "pdf":
        brief = MarketBrief.model_validate_json((folder / name).read_text())
        return Response(
            render_pdf(brief),
            media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="{thread_id}-brief.pdf"'},
        )
    return FileResponse(folder / name, media_type=mime, filename=f"{thread_id}-{name}")


@app.exception_handler(404)
async def spa_fallback(request: Request, exc):
    """Unknown non-API paths serve the React app (client-side routing)."""
    index = FRONTEND_DIST / "index.html"
    if not request.url.path.startswith("/api") and index.exists():
        return FileResponse(index)
    detail = getattr(exc, "detail", "Not found.")
    return JSONResponse({"detail": detail}, status_code=404)


if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="web")
else:

    @app.get("/", include_in_schema=False)
    async def root():
        return Response(
            "API is running. Build the frontend (cd frontend && npm run build) or use the Vite "
            "dev server on http://localhost:5173.",
            media_type="text/plain",
        )
