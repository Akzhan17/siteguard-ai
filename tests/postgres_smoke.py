"""Use only a disposable empty PostgreSQL database provided by the test operator."""
import os
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from services.api import app
from services.live import app as live
from src.platform_store import Workspace


def main():
    assert os.environ["QORGAN_TEST_DATABASE_URL"]
    reference = uuid4().hex
    with patch.dict(os.environ, {"QORGAN_DATABASE_URL": os.environ["QORGAN_TEST_DATABASE_URL"],
                                 "QORGAN_LIVE_KEY": "smoke", "QORGAN_API_KEY": "primary"}):
        store = Workspace("local")
        store.save({"created_at": "2026-12-05", "inspection_id": reference})
        kinds = ("project", "risk", "equipment", "equipment-assessment", "maintenance",
                 "evaluation", "live-event", "notification", "video-inspection")
        for kind in kinds:
            store.add(kind, {"reference": reference, "name": "Test", "status": "Test"}, identifier=reference)
        assert Workspace("local").list()[0]["inspection_id"] == reference
        reopened = Workspace("local")
        for kind in kinds:
            assert reopened.get(kind, reference)["reference"] == reference
        for _ in range(2):
            with TestClient(app) as api, TestClient(live) as live_client:
                def service(path):
                    return api.get(path, headers={"Authorization": "Bearer primary"}).json()
                with patch("services.live.service_call", service):
                    row = live_client.get("/operations", auth=("operator", "smoke")).json()["equipment"][0]
                    assert row["reference"] == reference
        assert not Workspace("independent").records("equipment-assessment")
        print("PostgreSQL workspace, re-opened connections, API and Live integration passed.")


if __name__ == "__main__":
    main()
