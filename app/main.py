"""FastAPI app: simple web UI + JSON API for gateway-config."""
import sqlite3
from urllib.parse import quote

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

import app.db as db
import app.gateway as gateway

app = FastAPI(title="Gateway Config")

_INITED_DB = set()


def _ensure_db():
    if db.DB_PATH not in _INITED_DB:
        db.init_db()
        _INITED_DB.add(db.DB_PATH)


@app.middleware("http")
async def ensure_db_middleware(request, call_next):
    _ensure_db()
    return await call_next(request)


def get_admin_client():
    return gateway.AdminClient()


def _state():
    return db.list_state()


TEMPLATE = """<!doctype html><html><head><meta charset="utf-8"><title>Gateway Config</title>
<style>
body{font-family:-apple-system,'PingFang SC',sans-serif;margin:24px;color:#0f172a;background:#f8fafc}
h1{font-size:20px} h2{font-size:15px;margin-top:22px} table{border-collapse:collapse;width:100%;background:#fff;margin-top:8px}
th,td{border:1px solid #e2e8f0;padding:6px 8px;font-size:12px;text-align:left} th{background:#f1f5f9}
form.inline{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:10px;margin:8px 0;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
input,select{padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px}
button{padding:5px 10px;border:0;border-radius:4px;background:#2563eb;color:#fff;font-size:12px;cursor:pointer}
button.del{background:#dc2626;padding:3px 8px}
.msg{background:#ecfdf5;border:1px solid #34d399;padding:8px;margin:10px 0;border-radius:6px;font-size:12px}
small{color:#64748b}
</style></head><body>
<h1>Gateway Config</h1>
<small>APISIX 独立配置管理：项目 / API Key / 路由 / 开通（白名单 + 项目 QPS） → 一键同步到网关（Admin API）</small>
__MSG__
<form class="inline" method="post" action="/ui/sync">
  <label><input type="checkbox" name="prune" value="true"> prune（删除网关中不在本地配置的对象）</label>
  <button type="submit">同步到网关</button>
</form>
<h2>项目（Consumer）</h2>
<form class="inline" method="post" action="/ui/projects">
  <input name="project_id" placeholder="project_id" required>
  <input name="name" placeholder="名称">
  <button>新增项目</button>
</form>
<table><tr><th>id</th><th>project_id</th><th>name</th><th></th></tr>__PROJECT_ROWS__</table>
<h2>API Key（Credential）</h2>
<form class="inline" method="post" action="/ui/keys">
  <select name="project_pk">__PROJ_OPTS__</select>
  <input name="app_id" placeholder="app_id（空则自动生成）">
  <input name="key" placeholder="API Key（空则自动生成）">
  <button>新增 Key</button>
</form>
<table><tr><th>id</th><th>project</th><th>app_id</th><th>key</th><th></th></tr>__KEY_ROWS__</table>
<h2>服务（Route + Upstream）</h2>
<form class="inline" method="post" action="/ui/services">
  <input name="service_id" placeholder="service_id（=route id）" required>
  <input name="entry_uri" placeholder="entry_uri 如 /svc" required>
  <input name="rewrite_uri" placeholder="rewrite_uri（可选）">
  <input name="upstream_host" placeholder="upstream_host" value="mock-upstream" required>
  <input name="upstream_port" placeholder="port" value="8080">
  <input name="methods" placeholder="methods" value="GET,POST,PUT,DELETE,OPTIONS">
  <input name="service_qps" placeholder="service_qps(0=不限)" value="0">
  <button>新增服务</button>
</form>
<table><tr><th>id</th><th>service_id</th><th>entry_uri</th><th>rewrite_uri</th><th>upstream</th><th>port</th><th>service_qps</th><th></th></tr>__SERVICE_ROWS__</table>
<h2>开通服务（白名单 + 项目 QPS）</h2>
<form class="inline" method="post" action="/ui/subscriptions">
  <select name="project_pk">__PROJ_OPTS__</select>
  <select name="service_pk">__SVC_OPTS__</select>
  <input name="qps" placeholder="项目 QPS" value="1">
  <label><input type="checkbox" name="enabled" value="true" checked> 启用</label>
  <button>保存开通</button>
</form>
<table><tr><th>project</th><th>service</th><th>enabled</th><th>qps</th><th></th></tr>__SUB_ROWS__</table>
</body></html>"""


def _rows(items, cols, kind):
    out = []
    for it in items:
        cells = "".join("<td>%s</td>" % it.get(c, "") for c in cols)
        cells += ('<td><form method="post" action="/ui/delete/%s/%s">'
                  '<button class="del">删除</button></form></td>' % (kind, it["id"]))
        out.append("<tr>" + cells + "</tr>")
    if not out:
        return '<tr><td colspan="%d">暂无</td></tr>' % (len(cols) + 1)
    return "\n".join(out)


def _render(msg=""):
    st = _state()
    proj_opts = "".join('<option value="%s">%s</option>' % (p["id"], p["project_id"]) for p in st["projects"])
    svc_opts = "".join('<option value="%s">%s</option>' % (s["id"], s["service_id"]) for s in st["services"])
    html = TEMPLATE
    html = html.replace("__MSG__", ('<div class="msg">%s</div>' % msg) if msg else "")
    html = html.replace("__PROJECT_ROWS__", _rows(st["projects"], ["id", "project_id", "name"], "projects"))
    html = html.replace("__KEY_ROWS__", _rows(st["keys"], ["id", "project_id", "app_id", "key"], "keys"))
    html = html.replace("__SERVICE_ROWS__", _rows(
        st["services"], ["id", "service_id", "entry_uri", "rewrite_uri", "upstream_host", "upstream_port", "service_qps"], "services"))
    html = html.replace("__SUB_ROWS__", _rows(st["subscriptions"], ["project_id", "service_id", "enabled", "qps"], "subscriptions"))
    html = html.replace("__PROJ_OPTS__", proj_opts)
    html = html.replace("__SVC_OPTS__", svc_opts)
    return html


def _redirect(msg):
    return RedirectResponse("/?msg=" + quote(msg), status_code=303)


@app.get("/", response_class=HTMLResponse)
def index(msg: str = ""):
    return HTMLResponse(_render(msg))


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ---------------- HTML form handlers ----------------
@app.post("/ui/projects")
def ui_add_project(project_id: str = Form(...), name: str = Form("")):
    try:
        db.add_project(project_id, name)
    except sqlite3.IntegrityError:
        return _redirect("项目已存在: " + project_id)
    return _redirect("项目已创建: " + project_id)


@app.post("/ui/keys")
def ui_add_key(project_pk: int = Form(...), app_id: str = Form(""), key: str = Form("")):
    try:
        db.add_key(project_pk, app_id, key)
    except sqlite3.IntegrityError:
        return _redirect("该项目的 app_id 已存在")
    return _redirect("API Key 已创建")


@app.post("/ui/services")
def ui_add_service(service_id: str = Form(...), entry_uri: str = Form(...),
                   rewrite_uri: str = Form(""), upstream_host: str = Form(...),
                   upstream_port: int = Form(8080), methods: str = Form("GET,POST,PUT,DELETE,OPTIONS"),
                   service_qps: int = Form(0)):
    try:
        db.add_service(service_id, entry_uri, upstream_host, upstream_port,
                       rewrite_uri, methods, service_qps)
    except sqlite3.IntegrityError:
        return _redirect("服务已存在: " + service_id)
    return _redirect("服务已创建: " + service_id)


@app.post("/ui/subscriptions")
def ui_set_subscription(project_pk: int = Form(...), service_pk: int = Form(...),
                        qps: int = Form(1), enabled: str = Form(None)):
    db.set_subscription(project_pk, service_pk, enabled is not None, qps)
    return _redirect("开通关系已保存")


@app.post("/ui/sync")
def ui_sync(prune: str = Form(None)):
    try:
        res = gateway.sync(get_admin_client(), _state(), prune=bool(prune))
        msg = "同步完成：put=%d delete=%d errors=%d" % (res["put"], res["delete"], len(res["errors"]))
    except gateway.GatewayError as exc:
        msg = "同步失败：%s" % exc
    return _redirect(msg)


@app.post("/ui/delete/{kind}/{pk}")
def ui_delete(kind: str, pk: int):
    if kind == "projects":
        db.delete_project(pk)
    elif kind == "keys":
        db.delete_key(pk)
    elif kind == "services":
        db.delete_service(pk)
    elif kind == "subscriptions":
        db.delete_subscription(pk)
    return _redirect("已删除")


# ---------------- JSON API ----------------
@app.get("/api/state")
def api_state():
    return _state()


@app.post("/api/projects")
def api_add_project(payload: dict):
    try:
        pk = db.add_project(payload.get("project_id", ""), payload.get("name", ""))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": pk}


@app.delete("/api/projects/{pk}")
def api_delete_project(pk: int):
    db.delete_project(pk)
    return {"deleted": pk}


@app.post("/api/keys")
def api_add_key(payload: dict):
    try:
        pk = db.add_key(int(payload["project_pk"]), payload.get("app_id", ""), payload.get("key", ""))
    except (sqlite3.IntegrityError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": pk}


@app.delete("/api/keys/{pk}")
def api_delete_key(pk: int):
    db.delete_key(pk)
    return {"deleted": pk}


@app.post("/api/services")
def api_add_service(payload: dict):
    try:
        pk = db.add_service(
            payload["service_id"], payload["entry_uri"], payload["upstream_host"],
            int(payload.get("upstream_port", 8080)), payload.get("rewrite_uri", ""),
            payload.get("methods", "GET,POST,PUT,DELETE,OPTIONS"), int(payload.get("service_qps", 0)))
    except (sqlite3.IntegrityError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": pk}


@app.delete("/api/services/{pk}")
def api_delete_service(pk: int):
    db.delete_service(pk)
    return {"deleted": pk}


@app.post("/api/subscriptions")
def api_set_subscription(payload: dict):
    try:
        db.set_subscription(int(payload["project_pk"]), int(payload["service_pk"]),
                            bool(payload.get("enabled", True)), int(payload.get("qps", 1)))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


@app.delete("/api/subscriptions/{pk}")
def api_delete_subscription(pk: int):
    db.delete_subscription(pk)
    return {"deleted": pk}


@app.post("/api/sync")
def api_sync(payload: dict | None = None):
    prune = bool((payload or {}).get("prune", False))
    try:
        return gateway.sync(get_admin_client(), _state(), prune=prune)
    except gateway.GatewayError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
