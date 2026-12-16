"""Example 2: a dropdown, a number field, and a table read back as data.

Three pages on the-internet.herokuapp.com, one job. Each write is read back
before the next step runs, so a page that silently rewrites input fails at
the field that did it rather than three steps later.
"""

from __future__ import annotations

from typing import Any

from playwright.async_api import Locator, Page

from context import JobContext
from errors import BotError
from locators import Ladder, fill_verified, select_verified
from . import task

BASE = "https://the-internet.herokuapp.com"


async def _read_table(table: Locator) -> list[dict[str, str]]:
    """Read a table with a header row into one dict per body row.

    Args:
        table: The table element, already resolved.

    Returns:
        A list of dicts keyed by header text. Rows with no cells are skipped,
        which is what keeps a trailing spacer row out of the result.
    """
    headers = [text.strip() for text in await table.locator("thead th").all_inner_texts()]
    rows: list[dict[str, str]] = []
    for row in await table.locator("tbody tr").all():
        cells = [text.strip() for text in await row.locator("td").all_inner_texts()]
        if cells:
            rows.append(dict(zip(headers, cells)))
    return rows


@task("sandbox")
async def run(ctx: JobContext) -> dict[str, Any]:
    """Exercise a dropdown, a number field and a table on a public sandbox.

    Args:
        ctx: Job context. Reads ``params["dropdown"]`` (default "Option 2")
            and ``params["number"]`` (default 42).

    Returns:
        A dict with the selected option, the number as typed, the row count
        and the parsed table.

    Raises:
        SelectorNotFound: If a control cannot be found by any rung.
        VerificationError: If a control does not keep what was written to it.
        BotError: If the table comes back empty, which means the page changed
            shape and the result would otherwise be a silent empty list.
    """
    page: Page = ctx.page
    wanted_option = str(ctx.params.get("dropdown") or "Option 2")
    wanted_number = str(ctx.params.get("number") or 42)

    ctx.log("dropdown page")
    await page.goto(f"{BASE}/dropdown", wait_until="domcontentloaded")
    select = await (
        Ladder(page, "the dropdown")
        .role("combobox", name="Dropdown List")
        .role("combobox")
        .label("Dropdown List")
        .resolve()
    )
    chosen = await select_verified(select, wanted_option, what="dropdown")
    ctx.log(f"dropdown reads back as {chosen!r}")

    ctx.log("number field page")
    await page.goto(f"{BASE}/inputs", wait_until="domcontentloaded")
    number = await (
        Ladder(page, "the number field")
        .role("spinbutton")
        .label("Input")
        .placeholder("Input")
        .resolve()
    )
    typed = await fill_verified(number, wanted_number, what="number field")
    ctx.log(f"number field reads back as {typed!r}")

    ctx.log("tables page")
    await page.goto(f"{BASE}/tables", wait_until="domcontentloaded")
    # Anchoring on a container with a stable id is fine. The ban is on using
    # CSS position to pick out controls, where a wrong match clicks something
    # you did not intend.
    table = page.locator("#table1")
    await table.wait_for(state="visible")
    rows = await _read_table(table)
    ctx.log(f"read {len(rows)} rows out of table 1")

    if not rows:
        raise BotError("table 1 came back empty, the page probably changed shape")

    return {
        "dropdown": chosen,
        "number": int(typed),
        "table_rows": len(rows),
        "table": rows,
    }
