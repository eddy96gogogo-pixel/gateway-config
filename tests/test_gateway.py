import pytest

import app.db as db
import app.gateway as gateway


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    db.init_db()
    return db


class FakeClient:
    def __init__(self):
        self.puts = []
        self.deletes = []
        self.resources = {"routes": [{"id": "stale-route"}], "upstreams": [], "consumers": []}

    def put(self, path, body):
        self.puts.append((path, body))
        return 200, {}

    def delete(self, path):
        self.deletes.append(path)
        return 200, {}

    def get(self, path):
        key = path.strip("/")
        items = [{"value": {"id": i.get("id"), "username": i.get("username")}}
                 for i in self.resources.get(key, [])]
        return 200, {"list": items}


def test_build_config_mapping(tmp_db):
    p1 = db.add_project("p1", "项目一")
    p2 = db.add_project("p2", "项目二")
    db.add_key(p1, "app1", "sk-1")
    svc = db.add_service("svc-a", "/svc-a", "mock-upstream", 8080, "/inner", "GET", 5)
    db.set_subscription(p1, svc, True, 3)

    cfg = gateway.build_config(db.list_state())
    assert cfg["consumers"]["p1"]["plugins"]["gw-limit-req"]["rates"] == {"svc-a": 3}
    assert "gw-limit-req" not in cfg["consumers"]["p2"]["plugins"]
    assert cfg["credentials"][0]["project_id"] == "p1"
    assert cfg["credentials"][0]["app_id"] == "app1"
    route = cfg["routes"]["svc-a"]
    assert route["uri"] == "/svc-a"
    assert route["upstream_id"] == "up-svc-a"
    assert route["plugins"]["consumer-restriction"]["whitelist"] == ["p1"]
    assert route["plugins"]["proxy-rewrite"]["uri"] == "/inner"
    assert route["plugins"]["limit-req"]["rate"] == 5
    assert cfg["upstreams"]["up-svc-a"]["nodes"] == {"mock-upstream:8080": 1}


def test_build_config_placeholder_whitelist(tmp_db):
    db.add_service("svc-b", "/svc-b", "mock-upstream")
    cfg = gateway.build_config(db.list_state())
    assert cfg["routes"]["svc-b"]["plugins"]["consumer-restriction"]["whitelist"] == ["__none__"]


def test_sync_idempotent_and_prune(tmp_db):
    p1 = db.add_project("p1", "项目一")
    svc = db.add_service("svc-a", "/svc-a", "mock-upstream")
    db.set_subscription(p1, svc, True, 2)
    fake = FakeClient()
    r1 = gateway.sync(fake, db.list_state())
    assert r1["errors"] == []
    n1 = len(fake.puts)
    r2 = gateway.sync(fake, db.list_state())
    assert len(fake.puts) == 2 * n1
    assert r2["errors"] == []
    gateway.sync(fake, db.list_state(), prune=True)
    assert "/routes/stale-route" in fake.deletes
