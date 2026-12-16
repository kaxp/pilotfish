"""Print any page the way the automation sees it.

    python dump_tree.py https://example.com

The output is the accessibility tree: every role and name on the page. It is
the list you write selectors against, and the first thing to run when a task
cannot find something.
"""

from __future__ import annotations

import asyncio
import sys

from playwright.async_api import async_playwright

from config import settings


async def dump(url: str) -> None:
    """Open a URL and print its accessibility tree.

    Args:
        url: Page to open.

    Raises:
        SystemExit: Never. Errors from Playwright propagate as usual.
    """
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=settings.headless, channel=settings.channel_or_none()
        )
        try:
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded")
            print(f"# {page.url}\n")
            print(await page.locator("body").aria_snapshot())
        finally:
            await browser.close()


def main(argv: list[str]) -> int:
    """Run the command line entry point.

    Args:
        argv: Arguments after the script name.

    Returns:
        Process exit code: 0 on success, 2 on bad usage.
    """
    if len(argv) != 2:
        print("usage: python dump_tree.py <url>")
        return 2
    asyncio.run(dump(argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
