"""Example 1: search Wikipedia, land on the article, read its title and URL.

The smallest honest version of the loop every task is built from: find the
field, fill it, submit, wait for the next page, read a value.
"""

from __future__ import annotations

from typing import Any

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from context import JobContext
from locators import Ladder, fill_verified
from . import task


@task("wikipedia")
async def run(ctx: JobContext) -> dict[str, Any]:
    """Search Wikipedia and return the article the search landed on.

    Args:
        ctx: Job context. Reads ``params["query"]``, defaulting to
            "Playwright (software)".

    Returns:
        A dict with the query, the article title and the final URL.

    Raises:
        SelectorNotFound: If the search box cannot be found by any rung.
        VerificationError: If the search box does not keep the typed query.
        PlaywrightTimeoutError: If the search never navigates.
    """
    page = ctx.page
    query = str(ctx.params.get("query") or "Playwright (software)").strip()

    ctx.log("opening wikipedia")
    await page.goto("https://en.wikipedia.org/wiki/Main_Page", wait_until="domcontentloaded")

    # Four ways to find the same box, so a redesign that keeps the meaning
    # keeps the task working.
    box = await (
        Ladder(page, "Wikipedia search box")
        .role("searchbox", name="Search")
        .role("combobox", name="Search")
        .label("Search")
        .placeholder("Search")
        .testid("searchInput")
        .resolve()
    )
    ctx.log(f"search box resolved as {box}")

    await fill_verified(box, query, what="Wikipedia search box")
    await box.press("Enter")

    # Two outcomes are normal: the article straight away, or a results page.
    try:
        await page.wait_for_url("**/wiki/**", wait_until="domcontentloaded", timeout=15000)
    except PlaywrightTimeoutError:
        ctx.log("no navigation after Enter, pressing the search button instead")
        await page.get_by_role("button", name="Search").first.click()
        await page.wait_for_url("**/wiki/**", wait_until="domcontentloaded", timeout=15000)

    if "Special:Search" in page.url:
        ctx.log("landed on the results page, taking the first result")
        first = page.locator(".mw-search-result-heading a").first
        await first.wait_for(state="visible")
        await first.click()
        await page.wait_for_load_state("domcontentloaded")

    heading = page.locator("#firstHeading")
    await heading.wait_for(state="visible")
    title = (await heading.inner_text()).strip()

    # A disambiguation page legitimately differs from the query, so this is a
    # warning rather than a failure. The title and URL still tell you what
    # actually happened, which is what a caller needs.
    if query.split()[0].lower() not in title.lower() and query.lower() not in page.url.lower():
        ctx.log(f"warning: asked for {query!r} and landed on {title!r}")

    return {"query": query, "title": title, "url": page.url}
