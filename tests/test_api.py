import pytest
from fastapi.testclient import TestClient

import app.db as db
import app.main as main


class FakeClient:
    def __init__(self):
        self.puts = []

    def put(self, path, body):
        self.puts.append((path, body))
        return 200, {}

    def delete(self, path):
        return 200, {}

    def get(self, path):
        return 200, {"list": []}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "api.db"))
    monkeypatch.setattr(main, "get_admin_client", lambda: FakeClient())
    return TestClient(main.app)


def test_crud_and_sync(client):
    assert client.get("/").status_code == 200
    assert client.post("/api/projects", json={"project_id": "p1", "name": "P1"}).status_code == 200
    assert client.post("/api/services", json={
        "service_id": "svc-a", "entry_uri": "/svc-a", "upstream_host": "mock-upstream"
    }).status_code == 200
    st = client.get("/api/state").json()
    pk = st["projects"][0]["id"]
    spk = st["services"][0]["id"]
    assert client.post("/api/keys", json={"project_pk": pk, "app_id": "app1", "key": "sk-test"}).status_code == 200
    assert client.post("/api/subscriptions", json={
        "project_pk": pk, "service_pk": spk, "enabled": True, "qps": 3
    }).status_code == 200
    res = client.post("/api/sync", json={"prune": False}).json()
    assert res["errors"] == []
    assert res["put"] == 4
    html = client.get("/").text
    assert "p1" in html and "svc-a" in html
