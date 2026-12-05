"""PROBE, not for merge (branch ring-stall-probe): CI's step "Playwright and Edge" runs this. It prints Playwright's
version, launches the runner's own Edge headless through it, prints the browser's version and closes, so that a launch
of the variant real (tests/edge_timeline.py run_real) that cannot start at all shows here and not as a stall. Only
prints; asks no page, so no host is asked."""

from importlib.metadata import version

from playwright.sync_api import sync_playwright

print(f"Playwright {version('playwright')}", flush=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
    try:
        print(f"Edge through Playwright: {browser.version}", flush=True)
    finally:
        browser.close()
print("Playwright and Edge: launched and closed", flush=True)
