"""Run against a deployed HTTPS app with anonymous workspace isolation enabled."""
import io
import json
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.getenv("SITEGUARD_TEST_URL", "")
EVIDENCE = Path(os.getenv("SITEGUARD_TEST_OUTPUT", ROOT / ".runtime" / "screenshots"))
CHANNEL = os.getenv("SITEGUARD_TEST_CHROME", "chromium")


def select_english(page):
    page.get_by_test_id("stSidebar").get_by_role("combobox").click()
    page.get_by_role("option", name="English (EN)", exact=True).click()


def verify_desktop(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 1050}, accept_downloads=True)
    page.set_default_timeout(20_000)
    page.goto(BASE_URL)
    select_english(page)
    expect(page.get_by_role("heading", name="Qorgan-AI", exact=True)).to_be_visible()
    expect(page.get_by_text("No worker data yet")).to_be_visible()
    page.screenshot(path=EVIDENCE / "dashboard.png", full_page=True)
    page.get_by_role("link", name="Start an inspection").click()
    expect(page.get_by_role("heading", name="AI inspection", exact=True)).to_be_visible()
    expect(page.get_by_text("No photo selected")).to_be_visible()
    analyze = page.get_by_role("button", name="Analyze Safety")
    expect(analyze).to_be_disabled()
    picker = page.locator('input[type="file"]')
    picker.set_input_files({"name": "broken.jpg", "mimeType": "image/jpeg", "buffer": b"broken"})
    expect(page.get_by_text("The file is unreadable.", exact=False)).to_be_visible()
    expect(analyze).to_be_disabled()
    picker.set_input_files(ROOT / "assets" / "sample_images" / "bridge.jpg")
    expect(analyze).to_be_enabled()
    analyze.click()
    expect(page.get_by_role("heading", name="Inspection results")).to_be_visible(timeout=60_000)
    expect(page.get_by_text("AI annotations", exact=True)).to_be_visible()
    expect(analyze).to_be_disabled()
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Download JSON report").click()
    report = json.loads(Path(downloaded.value.path()).read_text())
    assert report["filename"] == "bridge.jpg"
    assert report["device"] == "cpu"
    assert all(report["summary"][k] for k in ("people", "helmets", "vests"))
    assert all(d["box"][0] < d["box"][2] and d["box"][1] < d["box"][3] for d in report["detections"])
    page.screenshot(path=EVIDENCE / "inspection.png", full_page=True)
    page.get_by_text("Use a sample", exact=True).click()
    page.locator(".st-key-upload_panel").get_by_role("combobox").click()
    page.get_by_role("option", name="Earthworks").click()
    expect(analyze).to_be_enabled()
    analyze.click()
    expect(page.get_by_role("heading", name="Inspection results")).to_be_visible(timeout=60_000)
    expect(page.get_by_text("earthworks.jpg", exact=True).last).to_be_visible()
    expect(page.get_by_text("Missing safety vest", exact=True).first).to_be_visible()
    page.get_by_text("Upload a photo", exact=True).click()
    empty = io.BytesIO()
    Image.new("RGB", (400, 250)).save(empty, "PNG")
    picker.set_input_files({"name": "blank.png", "mimeType": "image/png", "buffer": empty.getvalue()})
    analyze.click()
    expect(page.get_by_text("No workers were detected.", exact=False)).to_be_visible(timeout=60_000)
    expect(page.get_by_text("Low contrast", exact=False)).to_be_visible()
    page.get_by_role("link", name="Inspection History").click()
    expect(page.get_by_role("heading", name="Inspection history")).to_be_visible()
    expect(page.get_by_text("blank.png", exact=True)).to_be_visible()
    compare = page.get_by_role("combobox").last
    compare.click()
    page.get_by_role("option").filter(has_text="bridge.jpg").click()
    compare.fill("earthworks")
    page.get_by_role("option").filter(has_text="earthworks.jpg").click()
    expect(page.get_by_test_id("stDataFrame").last).to_be_visible()
    page.get_by_text("Remove this inspection", exact=True).click()
    page.get_by_text("Confirm removal from history", exact=True).click()
    page.get_by_role("button", name="Delete inspection").click()
    expect(page.get_by_text("blank.png", exact=True)).to_have_count(0)
    page.get_by_test_id("stSidebarNav").get_by_text("Overview", exact=True).click()
    expect(page.get_by_text("Worker safety status", exact=True)).to_be_visible()
    expect(page.get_by_test_id("stPlotlyChart")).to_have_count(2)
    page.screenshot(path=EVIDENCE / "dashboard-populated.png", full_page=True)
    page.get_by_role("link", name="About Qorgan-AI").click()
    expect(page.get_by_role("heading", name="How the AI works")).to_be_visible()
    expect(page.get_by_test_id("stException")).to_have_count(0)
    page.close()


def verify_mobile(browser):
    mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    mobile.goto(BASE_URL)
    expect(mobile.get_by_role("heading", name="Qorgan-AI", exact=True)).to_be_visible()
    mobile.screenshot(path=EVIDENCE / "mobile.png", full_page=True)
    assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    mobile.get_by_role("link", name="Тексеруді бастау").click()
    expect(mobile.get_by_role("heading", name="ЖИ тексеруі", exact=True)).to_be_visible()
    assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    mobile.close()


if __name__ == "__main__":
    if not BASE_URL.startswith("https://"):
        raise SystemExit("Set SITEGUARD_TEST_URL to the public HTTPS deployment.")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=CHANNEL)
        verify_desktop(browser)
        verify_mobile(browser)
        browser.close()
    print("Browser smoke test passed on desktop and mobile.")
