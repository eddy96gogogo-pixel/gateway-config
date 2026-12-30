"""SQLite storage for gateway-config (projects / keys / services / subscriptions)."""
import os
import secrets
import sqlite3

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("DB_PATH", os.path.join(_ROOT, "gateway_config.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS api_keys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_pk INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  app_id TEXT NOT NULL,
  key TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  UNIQUE(project_pk, app_id)
);
CREATE TABLE IF NOT EXISTS services (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  service_id TEXT NOT NULL UNIQUE,
  entry_uri TEXT NOT NULL,
  rewrite_uri TEXT NOT NULL DEFAULT '',
  methods TEXT NOT NULL DEFAULT 'GET,POST,PUT,DELETE,OPTIONS',
  upstream_host TEXT NOT NULL,
  upstream_port INTEGER NOT NULL DEFAULT 8080,
  service_qps INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_pk INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  service_pk INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  enabled INTEGER NOT NULL DEFAULT 1,
  qps INTEGER NOT NULL DEFAULT 1,
  UNIQUE(project_pk, service_pk)
);
"""


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def list_state():
    with get_conn() as c:
        return {
            "projects": [dict(r) for r in c.execute("SELECT * FROM projects ORDER BY id")],
            "keys": [dict(r) for r in c.execute(
                "SELECT k.*, p.project_id FROM api_keys k JOIN projects p ON p.id = k.project_pk ORDER BY k.id")],
            "services": [dict(r) for r in c.execute("SELECT * FROM services ORDER BY id")],
            "subscriptions": [dict(r) for r in c.execute(
                "SELECT s.*, p.project_id, v.service_id FROM subscriptions s "
                "JOIN projects p ON p.id = s.project_pk JOIN services v ON v.id = s.service_pk ORDER BY s.id")],
        }


def add_project(project_id, name=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO projects(project_id, name) VALUES (?, ?)",
                        (project_id.strip(), name.strip()))
        return cur.lastrowid


def delete_project(pk):
    with get_conn() as c:
        c.execute("DELETE FROM projects WHERE id = ?", (pk,))


def add_key(project_pk, app_id="", key=""):
    app_id = (app_id or "").strip() or "app-" + secrets.token_hex(4)
    key = (key or "").strip() or "sk-" + secrets.token_hex(16)
    with get_conn() as c:
        cur = c.execute("INSERT INTO api_keys(project_pk, app_id, key) VALUES (?, ?, ?)",
                        (project_pk, app_id, key))
        return cur.lastrowid


def delete_key(pk):
    with get_conn() as c:
        c.execute("DELETE FROM api_keys WHERE id = ?", (pk,))


def add_service(service_id, entry_uri, upstream_host, upstream_port=8080,
                rewrite_uri="", methods="GET,POST,PUT,DELETE,OPTIONS", service_qps=0):
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO services(service_id, entry_uri, rewrite_uri, methods, upstream_host, upstream_port, service_qps) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (service_id.strip(), entry_uri.strip(), (rewrite_uri or "").strip(),
             (methods or "GET,POST,PUT,DELETE,OPTIONS").strip(), upstream_host.strip(),
             int(upstream_port), int(service_qps or 0)))
        return cur.lastrowid


def delete_service(pk):
    with get_conn() as c:
        c.execute("DELETE FROM services WHERE id = ?", (pk,))


def set_subscription(project_pk, service_pk, enabled=True, qps=1):
    with get_conn() as c:
        c.execute(
            "INSERT INTO subscriptions(project_pk, service_pk, enabled, qps) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(project_pk, service_pk) DO UPDATE SET enabled = excluded.enabled, qps = excluded.qps",
            (project_pk, service_pk, int(bool(enabled)), int(qps)))



def delete_subscription(pk):
    with get_conn() as c:
        c.execute("DELETE FROM subscriptions WHERE id = ?", (pk,))
