"""Example 3: stop for a human, then carry on from the same page.

This is the part a real product needs when a portal insists a person proves
they are there. The bot does not solve the gate and does not try to. It
stops, saves a screenshot, says what it needs, and waits. When the answer
arrives it continues on the page it was already on.

The demo uses a stub page served by this app, so nothing here touches a real
captcha. Point the URL at a real portal and the machinery is unchanged.
"""

from __future__ import annotations

from typing import Any

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from config import settings
from context import JobContext
from errors import GateNotCleared
from locators import Ladder, fill_verified, find_human_gate
from . import task


@task("captcha_demo")
async def run(ctx: JobContext) -> dict[str, Any]:
    """Load a gated page, pause for a human, then finish once it clears.

    Args:
        ctx: Job context. Reads ``params["code"]`` when present, which pins
            the stub's code so an automated test can drive the happy path.

    Returns:
        A dict with the gate description, whether it cleared, and the length
        of the answer, which is enough to confirm the round trip without
        storing the answer itself.

    Raises:
        SelectorNotFound: If the code field cannot be found.
        VerificationError: If the code field does not keep the answer.
        GateNotCleared: If the page still shows the gate after the answer was
            submitted.
    """
    page = ctx.page
    url = f"{settings.base_url}/stub/captcha"
    if ctx.params.get("code"):
        url += f"?code={ctx.params['code']}"

    ctx.log(f"opening the stub gate at {url}")
    await page.goto(url, wait_until="domcontentloaded")

    # The same check runs against a real portal: this is where the job stops.
    gate = await find_human_gate(page)
    if gate is None:
        ctx.log("no gate on the page, nothing to pause for")
        return {"gate": None, "cleared": True}

    ctx.log(f"gate detected: {gate}")
    answer = await ctx.needs_human(
        "A human has to clear the gate on this page. Read the code from the "
        "screenshot (or from the open browser) and POST it to "
        f'/jobs/{ctx.job_id}/resume as {{"answer": "..."}}.'
    )

    field = await (
        Ladder(page, "the code field")
        .label("Code")
        .role("textbox", name="Code")
        .placeholder("Code")
        .resolve()
    )
    await fill_verified(field, answer.strip().upper(), what="code field")
    await page.get_by_role("button", name="Continue").click()

    try:
        await page.locator("body[data-cleared]").wait_for(state="attached", timeout=10000)
    except PlaywrightTimeoutError:
        # A wrong answer leaves the page exactly as it was. Report the page's
        # own message rather than claiming a success it does not show.
        message = (await page.locator("#status").inner_text()).strip()
        raise GateNotCleared(message or "the page still shows the gate") from None

    ctx.log("gate cleared")
    return {"gate": gate, "cleared": True, "answer_length": len(answer)}
