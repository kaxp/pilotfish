"""The HTTP surface.

    POST /jobs                  queue a task, get an id back
    GET  /jobs/{id}             status, result, prompt, screenshot path, log
    POST /jobs/{id}/resume      answer a job that is waiting for a human
    GET  /jobs/{id}/screenshot  the saved PNG itself
    GET  /tasks                 what tasks exist
    GET  /stub/captcha          the fake gate the pause demo uses

Every route here is thin. Validation and the shape of the answer live here;
what the job does lives in ``tasks/``.
"""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

import db
import stub
import worker
from config import settings
from context import resume
from tasks import TASKS


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Own the browser and the worker for the lifetime of the process.

    Args:
        app: The application being started.

    Yields:
        Control back to FastAPI until shutdown, then stops the worker.
    """
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    db.init()
    await worker.start()
    print(f"pilotfish ready. tasks: {', '.join(sorted(TASKS))}", flush=True)
    try:
        yield
    finally:
        await worker.stop()


app = FastAPI(title="Pilotfish", version="0.1.0", lifespan=lifespan)


class JobRequest(BaseModel):
    """A request to run a task.

    Attributes:
        task: Registered task name.
        params: Task parameters. Whatever the task reads; empty is fine.
    """

    task: str
    params: dict[str, Any] = Field(default_factory=dict)


class ResumeRequest(BaseModel):
    """A human's answer to a paused job.

    Attributes:
        answer: What the person typed. The task decides what to do with it.
    """

    answer: str


@app.post("/jobs", status_code=202)
async def create_job(request: JobRequest) -> dict[str, Any]:
    """Queue a job and return its id.

    Args:
        request: Task name and params.

    Returns:
        The new job id and its initial status.

    Raises:
        HTTPException: 400 when the task name is not registered.
    """
    if request.task not in TASKS:
        raise HTTPException(
            status_code=400,
            detail=f"unknown task {request.task!r}. known tasks: {sorted(TASKS)}",
        )
    job_id = db.create_job(request.task, request.params)
    await worker.enqueue(job_id)
    return {"id": job_id, "task": request.task, "status": db.QUEUED}


@app.get("/jobs/{job_id}")
def read_job(job_id: str) -> dict[str, Any]:
    """Return one job in full.

    Args:
        job_id: Job identifier.

    Returns:
        The job row: status, params, result, error, prompt, screenshot path
        and log lines.

    Raises:
        HTTPException: 404 when there is no such job.
    """
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="no such job")
    return job


@app.post("/jobs/{job_id}/resume")
def resume_job(job_id: str, request: ResumeRequest) -> dict[str, Any]:
    """Hand a human's answer to a job paused at ``needs_human``.

    Args:
        job_id: Job identifier.
        request: The answer.

    Returns:
        The job id and its new status.

    Raises:
        HTTPException: 404 when there is no such job, 409 when the job is not
            paused, or when nothing was waiting for an answer any more.
    """
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="no such job")
    if job["status"] != db.NEEDS_HUMAN:
        raise HTTPException(
            status_code=409, detail=f"job is {job['status']}, not {db.NEEDS_HUMAN}"
        )
    if not resume(job_id, request.answer):
        raise HTTPException(status_code=409, detail="job is not waiting any more")
    return {"id": job_id, "status": db.RUNNING}


@app.get("/jobs/{job_id}/screenshot")
def job_screenshot(job_id: str) -> FileResponse:
    """Return the screenshot saved for a job.

    Args:
        job_id: Job identifier.

    Returns:
        The PNG as a file response.

    Raises:
        HTTPException: 404 when the job has no screenshot, or the file is gone.
    """
    job = db.get_job(job_id)
    if job is None or not job.get("screenshot"):
        raise HTTPException(status_code=404, detail="no screenshot for that job")
    path = Path(job["screenshot"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="screenshot file is gone")
    return FileResponse(path, media_type="image/png")


@app.get("/tasks")
def list_tasks() -> dict[str, Any]:
    """List the registered task names.

    Returns:
        A dict with a ``tasks`` key holding the sorted names.
    """
    return {"tasks": sorted(TASKS)}


@app.get("/stub/captcha", response_class=HTMLResponse)
def stub_captcha(code: str | None = None) -> str:
    """Serve the fake gate the pause demo uses.

    Args:
        code: Four characters to pin as the answer. Omitted, the code is
            random. Pinning it is how the automated test drives the happy
            path without a human.

    Returns:
        The gate page as HTML.
    """
    pinned = (code or "").strip().upper()
    if len(pinned) == 4 and pinned.isalnum():
        return stub.render(pinned)
    return stub.render(secrets.token_hex(2).upper()[:4])
