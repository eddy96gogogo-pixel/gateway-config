"""Build APISIX gateway config from local state and sync it via the Admin API."""
import json
import os
import urllib.error
import urllib.request

DEFAULT_ADMIN_URLS = (
    "http://127.0.0.1:9180/apisix/admin,"
    "http://127.0.0.1:9181/apisix/admin,"
    "http://127.0.0.1:9182/apisix/admin"
)
ADMIN_KEY = os.environ.get("ADMIN_KEY", "lab-admin-key")


def admin_urls():
    raw = os.environ.get("GATEWAY_ADMIN_URLS", DEFAULT_ADMIN_URLS)
    return [u.strip().rstrip("/") for u in raw.split(",") if u.strip()]


class GatewayError(RuntimeError):
    pass


class AdminClient:
    """Tiny APISIX Admin API client with failover across multiple admin URLs."""

    def __init__(self, urls=None, admin_key=None, timeout=8):
        self.urls = list(urls) if urls else admin_urls()
        self.admin_key = admin_key or ADMIN_KEY
        self.timeout = timeout

    def request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        last_err = None
        for base in self.urls:
            req = urllib.request.Request(
                base + path, data=data, method=method,
                headers={"X-API-KEY": self.admin_key, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    return resp.status, (json.loads(raw) if raw else {})
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    return exc.code, {}
                last_err = "HTTP %s on %s" % (exc.code, base)
            except Exception as exc:
                last_err = "%s on %s" % (exc, base)
        raise GatewayError("all admin urls failed: %s" % last_err)

    def put(self, path, body):
        return self.request("PUT", path, body)

    def delete(self, path):
        return self.request("DELETE", path)

    def get(self, path):
        return self.request("GET", path)


def _redis_conf():
    return {
        "redis_host": os.environ.get("GW_REDIS_HOST", "redis"),
        "redis_port": int(os.environ.get("GW_REDIS_PORT", "6379")),
        "redis_database": int(os.environ.get("GW_REDIS_DATABASE", "2")),
        "redis_timeout": int(os.environ.get("GW_REDIS_TIMEOUT", "500")),
        "redis_keepalive_timeout": 10000,
        "redis_keepalive_pool": 100,
    }


def build_config(state):
    """Translate local state into desired APISIX objects.

    Mapping:
      project        -> Consumer (username = project_id)
      api key        -> Credential under Consumer (id = app_id, key-auth key)
      service        -> Upstream (up-{service_id}) + Route (id = service_id)
      subscription   -> route consumer-restriction whitelist + consumer gw-limit-req rates
    """
    projects = {p["id"]: p for p in state["projects"]}
    services = {s["id"]: s for s in state["services"]}

    rates = {}
    whitelists = {}
    for sub in state["subscriptions"]:
        if not sub["enabled"]:
            continue
        proj = projects.get(sub["project_pk"])
        svc = services.get(sub["service_pk"])
        if not proj or not svc:
            continue
        rates.setdefault(proj["project_id"], {})[svc["service_id"]] = int(sub["qps"])
        whitelists.setdefault(svc["service_id"], []).append(proj["project_id"])

    consumers = {}
    for p in state["projects"]:
        plugins = {}
        proj_rates = rates.get(p["project_id"])
        if proj_rates:
            plugins["gw-limit-req"] = {
                "rates": proj_rates,
                "burst": 0,
                "policy": "redis",
                "allow_degradation": True,
                **_redis_conf(),
            }
        consumers[p["project_id"]] = {"username": p["project_id"], "plugins": plugins}

    credentials = []
    for k in state["keys"]:
        if not k["enabled"]:
            continue
        proj = projects.get(k["project_pk"])
        if not proj:
            continue
        credentials.append({
            "project_id": proj["project_id"],
            "app_id": k["app_id"],
            "body": {"plugins": {"key-auth": {"key": k["key"]}}},
        })

    upstreams = {}
    routes = {}
    for s in state["services"]:
        upstream_id = "up-%s" % s["service_id"]
        upstreams[upstream_id] = {
            "type": "roundrobin",
            "scheme": "http",
            "nodes": {"%s:%s" % (s["upstream_host"], s["upstream_port"]): 1},
        }
        proxy = {
            "headers": {
                "set": {
                    "User-Id": "$http_x_consumer_username",
                    "Application-Id": "$http_x_credential_identifier",
                },
                "remove": ["X-Consumer-Username", "X-Credential-Identifier"],
            }
        }
        if s["rewrite_uri"]:
            proxy["uri"] = s["rewrite_uri"]
        wl = whitelists.get(s["service_id"]) or ["__none__"]
        plugins = {
            "key-auth": {"header": "X-API-KEY", "hide_credentials": True},
            "consumer-restriction": {"whitelist": wl},
            "proxy-rewrite": proxy,
            "prometheus": {},
        }
        if s["service_qps"] and int(s["service_qps"]) > 0:
            rc = _redis_conf()
            plugins["limit-req"] = {
                "rate": int(s["service_qps"]),
                "burst": 0,
                "key_type": "var",
                "key": "host",
                "nodelay": True,
                "rejected_code": 429,
                "policy": "redis",
                "redis_host": rc["redis_host"],
                "redis_port": rc["redis_port"],
                "redis_database": rc["redis_database"],
                "redis_timeout": 3000,
            }
        routes[s["service_id"]] = {
            "name": s["service_id"],
            "uri": s["entry_uri"],
            "methods": [m.strip() for m in s["methods"].split(",") if m.strip()],
            "upstream_id": upstream_id,
            "plugins": plugins,
        }
    return {"consumers": consumers, "credentials": credentials,
            "upstreams": upstreams, "routes": routes}


def sync(client, state, prune=False):
    """Apply desired config to the gateway (PUT idempotent). Optionally prune unknown objects."""
    desired = build_config(state)
    result = {"put": 0, "delete": 0, "errors": []}

    def put(path, body):
        status, _ = client.put(path, body)
        if status not in (200, 201):
            result["errors"].append("%s -> HTTP %s" % (path, status))
            return
        result["put"] += 1

    for pid, body in desired["consumers"].items():
        put("/consumers/%s" % pid, body)
    for c in desired["credentials"]:
        put("/consumers/%s/credentials/%s" % (c["project_id"], c["app_id"]), c["body"])
    for uid, body in desired["upstreams"].items():
        put("/upstreams/%s" % uid, body)
    for rid, body in desired["routes"].items():
        put("/routes/%s" % rid, body)

    if prune:
        for kind, path in (("routes", "/routes"), ("upstreams", "/upstreams"), ("consumers", "/consumers")):
            status, data = client.get(path)
            if status != 200 or not isinstance(data, dict):
                continue
            keep = set(desired[kind])
            for item in data.get("list", []):
                val = item.get("value", item)
                ident = val.get("id") or val.get("username")
                if not ident:
                    ident = item.get("key", "").split("/")[-1]
                if ident and ident not in keep:
                    st, _ = client.delete("%s/%s" % (path, ident))
                    if st in (200, 204):
                        result["delete"] += 1
    return result
