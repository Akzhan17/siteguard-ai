"""Exercise the actual replay UI and model through in-process HTTPS route interception."""
import json
from time import monotonic
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from services.api import app
from services.live import app as live_app


def main():
    with TemporaryDirectory() as temp, patch.dict("os.environ", {
        "SITEGUARD_DB": temp + "/test.db", "QORGAN_API_KEY": "smoke", "QORGAN_LIVE_KEY": "smoke",
        "SITEGUARD_DEVICE": "cpu",
    }), TestClient(app) as api, TestClient(live_app) as live, sync_playwright() as playwright:
        def service(path, *, query=None, data=None, media=None):
            result = api.request("POST" if data else "GET", path, params=query, content=data,
                                 headers={"Authorization": "Bearer smoke", "Content-Type": media or "application/json"})
            result.raise_for_status()
            return result.json()
        samples = []
        with patch("services.live.service_call", service):
            browser = playwright.chromium.launch(channel="chrome", headless=True, args=[
                "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
            page = browser.new_page(permissions=["camera"])
            def route_request(route):
                request = route.request
                start = monotonic()
                result = live.request(request.method, request.url.split(".test", 1)[1], auth=("operator", "smoke"),
                                      content=request.post_data_buffer, headers={key: value for key, value in
                                      request.headers.items() if key in ("content-type", "x-qorgan-action", "range")})
                if "/frame?" in request.url:
                    assert result.status_code == 200
                    samples.append(round(monotonic() - start, 3))
                route.fulfill(status=result.status_code, headers=dict(result.headers), body=result.content)
            page.route("**/*", route_request)
            page.goto("https://qorgan.test")
            page.locator("#replay").click()
            expect(page.locator("video")).not_to_have_js_property("videoWidth", 0)
            page.locator("#monitor").click()
            expect(page.locator("#workers")).not_to_have_text("—", timeout=20000)
            page.locator("#halt").click()
            page.locator("#demo").click()
            expect(page.locator("video")).not_to_have_js_property("videoWidth", 0)
            page.locator("#zone").fill("0,0\n100,0\n100,100\n0,100")
            page.locator("#monitor").click()
            expect(page.locator("#workers")).not_to_have_text("—", timeout=20000)
            page.wait_for_timeout(4500)
            assert len(samples) >= 2
            assert page.locator("#proposals li").count() > 0
            page.locator("#halt").click()
            count = len(samples)
            page.wait_for_timeout(2250)
            assert len(samples) == count and page.locator("#analysis").is_hidden()
            assert page.locator("#monitor").is_disabled()
            page.locator("#locale").select_option("ru")
            expect(page.locator("#monitor")).to_have_text("Начать мониторинг")
            page.locator("#start").click()
            expect(page.locator("#state")).to_have_text("Камера подключена")
            page.locator("#keep").check()
            page.locator("#monitor").click()
            expect(page.locator("#workers")).not_to_have_text("—", timeout=15000)
            page.evaluate("window.observedTrack = document.querySelector('video').srcObject.getVideoTracks()[0]")
            page.locator("#halt").click()
            assert page.evaluate("window.observedTrack.readyState") == "ended"
            browser.close()
            print(json.dumps({"frame_processing_seconds": samples, "stopped": True}))


if __name__ == "__main__":
    main()
