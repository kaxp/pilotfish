"""Errors the automation raises on purpose.

Everything here is a statement about the page, not a bug in the code: the
element was not there, the value did not stick, or the gate was still
showing. Catching :class:`BotError` therefore catches everything a site can
do to a task, and nothing else.
"""

from __future__ import annotations


class BotError(Exception):
    """Base class for automation failures that are expected and explainable."""


class SelectorNotFound(BotError):
    """No rung of the selector ladder matched a visible element.

    Attributes:
        what: What the task was looking for, in plain words.
        tried: One line per rung, saying why that rung did not match.
        snapshot: The page's accessibility tree at the moment of failure, so
            the traceback already answers "what does the page actually call
            this thing?".
    """

    def __init__(self, what: str, tried: list[str], snapshot: str) -> None:
        self.what = what
        self.tried = list(tried)
        self.snapshot = snapshot
        rungs = "\n".join(f"  - {line}" for line in tried)
        super().__init__(
            f"could not find {what}. Tried:\n{rungs}\n\n"
            f"What the page offers instead:\n{snapshot[:4000]}"
        )


class VerificationError(BotError):
    """The action ran but the page does not hold what we meant to put there."""


class GateNotCleared(BotError):
    """A human was asked to clear a gate and the page still shows it."""
