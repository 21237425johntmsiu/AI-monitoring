"""Playwright browser lifecycle management."""

import logging
from contextlib import asynccontextmanager

from playwright.async_api import async_playwright

from ..config import BROWSER_ARGS, BROWSER_CONFIG

logger = logging.getLogger(__name__)


@asynccontextmanager
async def managed_browser():
    """Context manager for Playwright browser lifecycle.

    Usage:
        async with managed_browser() as (browser, context):
            page = await context.new_page()
            ...
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=BROWSER_CONFIG["headless"],
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await browser.new_context(
            ignore_https_errors=BROWSER_CONFIG["ignore_https_errors"],
            viewport=BROWSER_CONFIG["viewport"],
        )
        try:
            yield browser, context
        finally:
            await browser.close()


@asynccontextmanager
async def managed_browser_with_cookies(cookies):
    """Context manager that also injects auth cookies.

    Usage:
        async with managed_browser_with_cookies(auth_cookies) as (browser, context):
            page = await context.new_page()
            ...
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=BROWSER_ARGS)
        context = await browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1920, "height": 1080},
        )
        await context.add_cookies(cookies)
        try:
            yield browser, context
        finally:
            await browser.close()
