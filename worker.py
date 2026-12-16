"""The queue and the browser.

The route never drives Playwright. It writes a row, drops the id on a queue
and returns. That split is what keeps an HTTP request from being held open
by a slow portal, and it is where a real deployment would put Redis.

One worker runs at a time. Two would be safe, but one keeps the log readable
while you are learning what a task does.
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Any, Awaitable, Callable

from playwright.async_api import Browser, Playwright, async_playwright

import db
from config import settings
from context import JobContext

TaskFn = Callable[[JobContext], Awaitable[dict[str, Any]]]

_queue: asyncio.Queue[str] = asyncio.Queue()
_playwright: Playwright | None = None
_browser: Browser | None = None
_worker_task: asyncio.Task[None] | None = None


async def start() -> None:
    """Launch the browser and start the worker loop.

    Call once at application startup, before the first request is served.
    """
    global _playwright, _browser, _worker_task
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    _playwright = await async_playwright().start()
    _browser = await _playwright.chromium.launch(
        headless=settings.headless,
        slow_mo=settings.slow_mo_ms,
        channel=settings.channel_or_none(),
    )
    print(
        f"browser launched (headless={settings.headless}, "
        f"channel={settings.browser_channel or 'bundled chromium'})",
        flush=True,
    )
    _worker_task = asyncio.create_task(_run_forever(), name="pilotfish-worker")


async def stop() -> None:
    """Stop the worker loop and close the browser.

    Call at application shutdown. Queued jobs that never started are lost;
    that is the cost of an in-process queue and the reason to move to Redis
    when jobs must survive a restart.
    """
    global _worker_task, _browser, _playwright
    if _worker_task is not None:
        _worker_task.cancel()
        await asyncio.gather(_worker_task, return_exceptions=True)
        _worker_task = None
    if _browser is not None:
        await _browser.close()
        _browser = None
    if _playwright is not None:
        await _playwright.stop()
        _playwright = None


async def enqueue(job_id: str) -> None:
    """Put a job id on the queue.

    Args:
        job_id: Identifier of a row already written to ``jobs``.
    """
    await _queue.put(job_id)


async def _run_forever() -> None:
    """Consume the queue until cancelled.

    The loop must outlive any single job, so it catches and reports per-job
    failures instead of letting one bad task kill the worker.
    """
    while True:
        job_id = await _queue.get()
        try:
            await _run_job(job_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            traceback.print_exc()
        finally:
            _queue.task_done()


async def _run_job(job_id: str) -> None:
    """Run one job to a terminal state.

    Args:
        job_id: Identifier of the job row to run.
    """
    from tasks import TASKS  # imported here so task modules can import freely

    job = db.get_job(job_id)
    if job is None:
        return

    task_fn: TaskFn | None = TASKS.get(job["task"])
    if task_fn is None:
        db.update_job(job_id, status=db.ERROR, error=f"unknown task {job['task']!r}")
        return

    key = db.cache_key(job["task"], job["params"])
    cached = db.cache_get(key)
    if cached is not None:
        db.update_job(job_id, status=db.DONE, result=cached, cached=1)
        print(f"[{job_id}] cache hit, nothing to run", flush=True)
        return

    if _browser is None:
        db.update_job(job_id, status=db.ERROR, error="browser is not running")
        return

    db.update_job(job_id, status=db.RUNNING)
    context = await _browser.new_context()
    page = await context.new_page()
    page.set_default_timeout(settings.nav_timeout_ms)
    page.set_default_navigation_timeout(settings.nav_timeout_ms)
    ctx = JobContext(job_id, job["task"], job["params"], page)

    try:
        result = await task_fn(ctx)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        db.update_job(job_id, status=db.ERROR, error=message, screenshot=await _safe_shot(ctx))
        ctx.log(f"failed: {message}")
        traceback.print_exc()
    else:
        db.update_job(job_id, status=db.DONE, result=result, error=None)
        db.cache_put(key, job["task"], job["params"], result)
        ctx.log("done")
    finally:
        await context.close()


async def _safe_shot(ctx: JobContext) -> str | None:
    """Take an error screenshot without hiding the original failure.

    Args:
        ctx: The job being torn down.

    Returns:
        The screenshot path, or None when the page could not be captured,
        which happens when the failure was the browser itself.
    """
    try:
        return await ctx.screenshot("error")
    except Exception:
        return None
