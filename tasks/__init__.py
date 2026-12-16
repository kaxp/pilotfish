"""The task registry.

A task is an async function that takes a :class:`context.JobContext` and
returns a JSON-serialisable dict. That dict becomes the job result and the
cache entry, so its shape is part of the API.

Tasks are registered by decorator at import time. The worker imports this
module lazily, which is what lets task modules import the rest of the app
without a cycle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Awaitable, Callable

if TYPE_CHECKING:
    from context import JobContext

TaskFn = Callable[["JobContext"], Awaitable[dict[str, Any]]]

TASKS: dict[str, TaskFn] = {}


def task(name: str) -> Callable[[TaskFn], TaskFn]:
    """Register a task function under a name used by ``POST /jobs``.

    Args:
        name: Public task name, for example "wikipedia".

    Returns:
        A decorator that records the function and returns it unchanged.

    Raises:
        ValueError: If the name is already registered, which would otherwise
            silently replace a task depending on import order.
    """

    def register(fn: TaskFn) -> TaskFn:
        if name in TASKS:
            raise ValueError(f"task {name!r} is already registered")
        TASKS[name] = fn
        return fn

    return register


# Imported for their side effect: each module registers itself above.
from . import captcha_demo, sandbox, wikipedia  # noqa: E402,F401
