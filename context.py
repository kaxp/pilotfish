"""The object a task receives, and the channel that wakes it back up.

A task gets the page, its params, and four verbs. It cannot reach the queue
or the database, which is what keeps tasks interchangeable: any task can be
replaced by any other without the worker knowing.

The pause lives here rather than in the worker because it is the only part
of the job lifecycle a task drives directly.
"""

from __future__ import annotations

import asyncio
from typing import Any

from playwright.async_api import Page

import db
from config import settings

# Jobs waiting on a person, keyed by job id. The future is resolved by the
# HTTP layer when the answer arrives, which is why this dict lives at module
# scope: it is the handoff point between the request and the running task.
_waiting: dict[str, asyncio.Future[str]] = {}


def resume(job_id: str, answer: str) -> bool:
    """Hand a human's answer to a job that is waiting for one.

    Args:
        job_id: Job identifier.
        answer: Whatever the human typed.

    Returns:
        True when a waiting job was resumed, False when nothing was waiting,
        which means the job finished, failed or was never paused.
    """
    future = _waiting.get(job_id)
    if future is None or future.done():
        return False
    future.set_result(answer)
    return True


def is_waiting(job_id: str) -> bool:
    """Report whether a job is currently paused on a human.

    Args:
        job_id: Job identifier.

    Returns:
        True when the job has a future waiting to be resolved.
    """
    return job_id in _waiting


class JobContext:
    """Everything one running job can see and do.

    Args:
        job_id: Identifier of the row in ``jobs``.
        task: Registered task name, used to prefix log lines.
        params: Task parameters, exactly as they arrived in the request.
        page: The Playwright page this job owns. It is closed when the job
            ends, so a task must not keep a reference to it.

    Attributes:
        job_id (str): Identifier of the row in ``jobs``.
        task (str): Registered task name.
        params (dict[str, Any]): Task parameters.
        page (Page): The page this job owns.
    """

    def __init__(self, job_id: str, task: str, params: dict[str, Any], page: Page) -> None:
        self.job_id = job_id
        self.task = task
        self.params = params
        self.page = page

    def log(self, message: str) -> None:
        """Write one line to stdout and to the job's stored log.

        Args:
            message: Text to record. The task name is added as a prefix.
        """
        line = f"{self.task}: {message}"
        print(f"[{self.job_id}] {line}", flush=True)
        db.append_log(self.job_id, line)

    async def screenshot(self, label: str) -> str:
        """Save a full-page screenshot under the job's run directory.

        Args:
            label: Short name for the moment, used as the filename. For
                example "needs_human" or "error".

        Returns:
            Path to the saved PNG.
        """
        path = settings.runs_dir / self.job_id / f"{label}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        await self.page.screenshot(path=str(path), full_page=True)
        return str(path)

    async def needs_human(self, prompt: str) -> str:
        """Stop the job until a person answers, then return their answer.

        The job moves to ``needs_human``, a screenshot is saved, and the
        worker blocks on a future with the page still open. Whatever the
        person did in the browser is therefore still there when the task
        resumes.

        This waits indefinitely by design. A product needs a timeout and a
        reaper here; a laptop does not.

        Args:
            prompt: What the person has to do, in their words. It is stored on
                the job so ``GET /jobs/{id}`` can show it.

        Returns:
            The answer posted to ``POST /jobs/{id}/resume``.
        """
        shot = await self.screenshot("needs_human")
        db.update_job(self.job_id, status=db.NEEDS_HUMAN, prompt=prompt, screenshot=shot)
        self.log(f"paused for a human: {prompt}")

        future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        _waiting[self.job_id] = future
        try:
            answer = await future
        finally:
            _waiting.pop(self.job_id, None)

        db.update_job(self.job_id, status=db.RUNNING, prompt=None)
        self.log(f"resumed with an answer of {len(answer)} characters")
        return answer
