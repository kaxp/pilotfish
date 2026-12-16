"""Finding elements by meaning, and proving a write landed.

The ladder, tried in this order every time:

    1. get_by_role         what the element is, and what it is called
    2. get_by_label        the label beside a field
    3. get_by_placeholder  the hint text inside a field
    4. get_by_text         the words on or around the element
    5. get_by_test_id      an id the developers left for tests

CSS paths and ``nth-child`` are deliberately absent from this module. A CSS
path describes where an element sits, not what it is, so it survives a
redesign while quietly pointing at something else:

    Wrong:
        page.locator("form > div:nth-child(3) input").fill("Jaipur")

    Right:
        await fill_verified(await Ladder(page, "search box").role("searchbox").resolve(), "Jaipur")

The first version keeps working after a redesign and types into whatever
moved into that slot. The second fails loudly with the list of rungs it
tried, which is a bug report you can act on.

This file is called ``locators.py`` rather than ``selectors.py`` because a
module with that name shadows the standard library one and breaks unrelated
things, starting with ``python3 -m venv``.
"""

from __future__ import annotations

from typing import Any

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from errors import SelectorNotFound, VerificationError

# Markers that mean a person has to clear something before the job can go on.
# Finding the gate is not solving it: the job stops and a human takes over.
HUMAN_GATE_MARKERS: tuple[tuple[str, str], ...] = (
    ("[data-needs-human]", "the page marked itself as needing a human"),
    ("iframe[src*='recaptcha']", "reCAPTCHA widget"),
    ("iframe[src*='hcaptcha']", "hCaptcha widget"),
    ("iframe[src*='turnstile']", "Cloudflare Turnstile widget"),
    ("#captcha", "element with id captcha"),
)


class Ladder:
    """An ordered list of ways to find one element, resolved to the first that works.

    Each rung is added by a method that returns ``self``, so a lookup reads
    as the order it is tried in::

        box = await (
            Ladder(page, "Wikipedia search box")
            .role("searchbox", name="Search")
            .label("Search")
            .placeholder("Search")
            .resolve()
        )

    Args:
        page: The page to search.
        what: What you are looking for, in plain words. Used in the error
            message when no rung matches.
        visible_timeout_ms: How long to wait for a candidate that exists to
            become visible before moving to the next rung.

    Attributes:
        page (Page): The page being searched.
        what (str): The description passed in, echoed in errors.
    """

    def __init__(self, page: Page, what: str, visible_timeout_ms: int = 1500) -> None:
        self.page = page
        self.what = what
        self.visible_timeout_ms = visible_timeout_ms
        self._candidates: list[tuple[str, Locator]] = []

    def role(self, role: str, name: str | None = None, exact: bool | None = None) -> "Ladder":
        """Add an accessibility-role rung.

        Args:
            role: ARIA role, for example "searchbox", "combobox", "button".
            name: Accessible name. Matching is by substring unless ``exact``
                is True, so "Search" also matches a box called "Search
                Wikipedia".
            exact: Set True to require the whole accessible name.

        Returns:
            This ladder, for chaining.
        """
        kwargs: dict[str, Any] = {}
        if name is not None:
            kwargs["name"] = name
        if exact is not None:
            kwargs["exact"] = exact
        described = f"role={role}" + (f" name={name!r}" if name else "")
        self._candidates.append((described, self.page.get_by_role(role, **kwargs)))
        return self

    def label(self, text: str, exact: bool | None = None) -> "Ladder":
        """Add a label rung, for a field with a visible or associated label.

        Args:
            text: Label text.
            exact: Set True to require an exact match.

        Returns:
            This ladder, for chaining.
        """
        kwargs: dict[str, Any] = {}
        if exact is not None:
            kwargs["exact"] = exact
        self._candidates.append((f"label={text!r}", self.page.get_by_label(text, **kwargs)))
        return self

    def placeholder(self, text: str) -> "Ladder":
        """Add a placeholder rung, for a field that only has hint text.

        Args:
            text: Placeholder text.

        Returns:
            This ladder, for chaining.
        """
        self._candidates.append(
            (f"placeholder={text!r}", self.page.get_by_placeholder(text))
        )
        return self

    def text(self, text: str, exact: bool | None = None) -> "Ladder":
        """Add a visible-text rung.

        Args:
            text: Text to match.
            exact: Set True to require an exact match.

        Returns:
            This ladder, for chaining.
        """
        kwargs: dict[str, Any] = {}
        if exact is not None:
            kwargs["exact"] = exact
        self._candidates.append((f"text={text!r}", self.page.get_by_text(text, **kwargs)))
        return self

    def testid(self, test_id: str) -> "Ladder":
        """Add a test-id rung, for elements marked by the developers.

        Args:
            test_id: Value of the ``data-testid`` attribute.

        Returns:
            This ladder, for chaining.
        """
        self._candidates.append((f"testid={test_id!r}", self.page.get_by_test_id(test_id)))
        return self

    async def resolve(self) -> Locator:
        """Return the first candidate that exists and is visible.

        Returns:
            A locator narrowed to the single element that matched.

        Raises:
            SelectorNotFound: If no rung matched. The error carries one line
                per rung and the page's accessibility tree.
        """
        tried: list[str] = []
        for described, locator in self._candidates:
            try:
                count = await locator.count()
            except PlaywrightError as exc:
                tried.append(f"{described} (invalid: {exc.message.splitlines()[0]})")
                continue
            if count == 0:
                tried.append(f"{described} (0 matches)")
                continue
            first = locator.first
            try:
                await first.wait_for(state="visible", timeout=self.visible_timeout_ms)
            except PlaywrightTimeoutError:
                tried.append(f"{described} ({count} matches, none visible)")
                continue
            return first
        raise SelectorNotFound(self.what, tried, await aria_snapshot(self.page))


async def aria_snapshot(page: Page) -> str:
    """Render a page as roles and names.

    This is the list you write selectors against, so it is also the most
    useful thing to attach to a failure.

    Args:
        page: The page to describe.

    Returns:
        The accessibility tree of the page body, or a note explaining why it
        could not be produced.
    """
    try:
        return await page.locator("body").aria_snapshot()
    except PlaywrightError as exc:
        return f"(aria snapshot unavailable: {exc.message.splitlines()[0]})"


async def fill_verified(locator: Locator, value: str, what: str = "field") -> str:
    """Type a value into a field and confirm the field kept it.

    Fill, read the value back, then act. This catches the two failures that
    are otherwise silent: a wrong label (you filled the postcode box
    believing it was the name) and a silent rewrite (the page reformatted
    your date or replaced your station code).

    If a site normalises input, compare the normalised value rather than
    dropping the check.

    Args:
        locator: The field to write to, already resolved.
        value: Text to type.
        what: Name of the field for the error message.

    Returns:
        The value the field actually holds after typing.

    Raises:
        VerificationError: If the field holds anything other than ``value``.
    """
    await locator.fill(str(value))
    actual = await locator.input_value()
    if actual != str(value):
        raise VerificationError(f"{what}: typed {value!r} but the field holds {actual!r}")
    return actual


async def select_verified(locator: Locator, label: str, what: str = "dropdown") -> str:
    """Pick an option and confirm the dropdown says it is on that option.

    Args:
        locator: The select element, already resolved.
        label: Visible text of the option to choose.
        what: Name of the dropdown for the error message.

    Returns:
        The selected option's text, as the page reports it.

    Raises:
        VerificationError: If the dropdown ends up on a different option.
    """
    await locator.select_option(label=label)
    actual: str = await locator.evaluate(
        "el => el.selectedOptions && el.selectedOptions[0]"
        " ? el.selectedOptions[0].textContent.trim() : ''"
    )
    if actual != label:
        raise VerificationError(f"{what}: asked for {label!r} but it shows {actual!r}")
    return actual


async def find_human_gate(page: Page) -> str | None:
    """Report whether the page is waiting for a person, and why.

    Args:
        page: The page to inspect.

    Returns:
        A short description of the gate when one is present, otherwise None.
    """
    for selector, reason in HUMAN_GATE_MARKERS:
        try:
            if await page.locator(selector).count() > 0:
                return reason
        except PlaywrightError:
            continue
    return None
