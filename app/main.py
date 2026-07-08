"""
FastAPI entrypoint.

POST /agent
    Body: {"request": "..."}
    Runs the full autonomous pipeline:
        1. Validate the incoming request (guardrail)
        2. Plan   -> planner.build_plan()          (autonomous planning)
        3. Execute-> executor.execute_plan()        (step-by-step execution,
                                                       with retry/fallback per step)
        4. Build  -> docx_builder.build_docx()       (final artifact)
    Returns a JSON summary (plan, execution log, assumptions, llm_mode) plus
    a download link for the generated .docx.

GET /download/{file_name}
    Serves a previously generated document.

GET /health
    Basic liveness probe.
"""
import os
import re
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.config import settings
from app.docx_builder import build_docx
from app.executor import execute_plan
from app.llm_client import LLMClient
from app.planner import build_plan, plan_to_todo_list
from app.schemas import AgentRequest, AgentResponse, TaskStep

app = FastAPI(
    title="Autonomous Document Agent",
    description="Accepts a natural language request, plans, executes, and returns a polished .docx",
    version="1.0.0",
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "app", "static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _validate_request_guardrail(text: str) -> None:
    """Basic request validation / guardrails, independent of the mandatory
    retry-and-fallback feature. Keeps obviously unusable input from
    reaching the (possibly costly) LLM call at all."""
    stripped = text.strip()
    if len(stripped) < settings.MIN_REQUEST_LENGTH:
        raise HTTPException(status_code=422, detail="Request is too short to plan a meaningful document.")
    if len(stripped) > settings.MAX_REQUEST_LENGTH:
        raise HTTPException(status_code=422, detail=f"Request exceeds {settings.MAX_REQUEST_LENGTH} characters.")
    # Reject obvious prompt-injection / instruction-override attempts targeting the agent itself.
    if re.search(r"ignore (all |any )?(previous|prior|all|above)?\s*instructions", stripped, re.IGNORECASE):
        raise HTTPException(status_code=400, detail="Request rejected by guardrail: instruction override detected.")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def ui():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.post("/agent", response_model=AgentResponse)
def run_agent(payload: AgentRequest):
    request_text = payload.request
    _validate_request_guardrail(request_text)

    llm = LLMClient()

    # ---- 1. Plan --------------------------------------------------------
    try:
        plan, _ = build_plan(request_text, llm)
    except ValidationError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to build a valid plan: {exc}") from exc

    todo_list = plan_to_todo_list(plan)

    # ---- 2. Execute ------------------------------------------------------
    sections_content, log = execute_plan(plan, request_text, llm)

    # ---- 3. Build artifact ------------------------------------------------
    safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", plan.title).strip("_") or "document"
    file_name = f"{safe_title}_{uuid.uuid4().hex[:8]}.docx"
    build_docx(plan, sections_content, request_text, file_name)

    llm_mode = "fallback" if llm.used_fallback else "live"

    summary = (
        f"Generated a {plan.document_type.lower()} titled '{plan.title}' with "
        f"{len(plan.sections)} sections"
        + (f", using {len(plan.assumptions)} recorded assumption(s)" if plan.assumptions else "")
        + f". LLM mode: {llm_mode}."
    )

    return AgentResponse(
        request=request_text,
        document_type=plan.document_type,
        title=plan.title,
        assumptions=plan.assumptions,
        plan=todo_list,
        execution_log=log,
        llm_mode=llm_mode,
        file_name=file_name,
        download_url=f"/download/{file_name}",
        summary=summary,
    )


@app.get("/download/{file_name}")
def download(file_name: str):
    import os

    path = os.path.join(settings.OUTPUT_DIR, file_name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=file_name,
    )
