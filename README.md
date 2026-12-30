# Gateway Config

一个独立的、开源的网关配置管理项目：用简洁的 Web 管理页 / JSON API / CLI 维护项目、API Key、服务路由与限流开通，并通过 APISIX Admin API 同步到网关（支持多 Admin 地址故障转移）。

> 本项目为个人学习项目，独立编写，与任何公司无关，不包含任何第三方专有代码或配置。
> 配套的网关运行项目见 `apisix-gateway-lab`：https://github.com/eddy96gogogo-pixel/apisix-gateway-lab（本仓库只做控制面配置，不包含网关进程）。

## 功能

- 项目管理 → APISIX Consumer（`username = project_id`）
- API Key → Consumer 下的 Credential（`id = app_id`，`key-auth.key`）
- 服务管理 → Upstream（`up-{service_id}`）+ Route（`id = service_id`，`entry_uri`、可选 `rewrite_uri`、`methods`、`service_qps`）
- 开通服务 → route 的 `consumer-restriction.whitelist` + consumer 的 `gw-limit-req.rates`（项目×服务 QPS）
- 一键同步（幂等 PUT，支持多 Admin URL 故障转移）与 `prune` 对账（删除网关中不在本地 DB 的路由/上游/Consumer）
- 简易 Web 管理页（/）、JSON API（/api/*）、CLI（`python -m app.cli sync`）

## 对象映射

| 本项目管理对象 | APISIX 对象 | 说明 |
|---|---|---|
| Project | Consumer | `PUT /consumers/{project_id}`，挂 `gw-limit-req`（rates） |
| ApiKey | Credential | `PUT /consumers/{project_id}/credentials/{app_id}`，`key-auth.key` |
| Service | Upstream + Route | `PUT /upstreams/up-{service_id}`、`PUT /routes/{service_id}` |
| Subscription | 白名单 + rates | 写入 route 的 `consumer-restriction.whitelist` 与 consumer 的 `gw-limit-req.rates`（无开通时 whitelist 用占位 `__none__`） |

Route 插件：`key-auth`（X-API-KEY, hide_credentials）→ `consumer-restriction`（whitelist）→ `proxy-rewrite`（注入 `User-Id`/`Application-Id`，可选 `uri` 重写）→ `prometheus`；服务配置了 `service_qps>0` 时追加 `limit-req`（服务级总闸，key=host，Redis）。

## 快速开始

~~~bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh                     # http://127.0.0.1:8000
~~~

环境变量（可选）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DB_PATH` | 仓库根目录 `gateway_config.db` | SQLite 文件 |
| `GATEWAY_ADMIN_URLS` | `http://127.0.0.1:9180/apisix/admin,http://127.0.0.1:9181/apisix/admin,http://127.0.0.1:9182/apisix/admin` | 多个 Admin 地址按顺序故障转移 |
| `ADMIN_KEY` | `lab-admin-key` | Admin API 的 `X-API-KEY` |
| `GW_REDIS_HOST` / `GW_REDIS_PORT` / `GW_REDIS_DATABASE` / `GW_REDIS_TIMEOUT` | `redis` / `6379` / `2` / `500` | 生成限流插件配置用的 Redis 连接参数 |

## JSON API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/state` | 本地状态（projects / keys / services / subscriptions） |
| POST | `/api/projects` | `{project_id, name}` |
| DELETE | `/api/projects/{pk}` | 删除项目 |
| POST | `/api/keys` | `{project_pk, app_id?, key?}`（空则自动生成） |
| DELETE | `/api/keys/{pk}` | 删除 Key |
| POST | `/api/services` | `{service_id, entry_uri, upstream_host, upstream_port?, rewrite_uri?, methods?, service_qps?}` |
| DELETE | `/api/services/{pk}` | 删除服务 |
| POST | `/api/subscriptions` | `{project_pk, service_pk, enabled, qps}` |
| DELETE | `/api/subscriptions/{pk}` | 删除开通 |
| POST | `/api/sync` | `{prune?: bool}` → `{put, delete, errors}` |

Web 管理页（`/`）提供以上对象的表单与「同步到网关」按钮（可勾选 prune）。

## CLI

~~~bash
.venv/bin/python -m app.cli sync            # 仅 PUT 同步（幂等）
.venv/bin/python -m app.cli sync --prune    # 同步并删除网关中多余对象
~~~

## 测试

~~~bash
.venv/bin/pytest -q
~~~

测试使用临时 SQLite 与 Fake AdminClient（不依赖真实网关）：payload 映射、`__none__` 占位白名单、同步幂等 / prune、Web 与 JSON API CRUD。

## 目录结构

~~~
gateway_config/
├── app/
│   ├── db.py         # SQLite schema + CRUD
│   ├── gateway.py    # Admin API 客户端 + payload 生成 + sync/prune
│   ├── main.py       # FastAPI：Web 页面 + JSON API
│   └── cli.py        # 命令行同步
├── tests/            # pytest（test_gateway.py / test_api.py）
├── scripts/audit_leaks.sh
├── requirements.txt
├── run.sh
└── .github/workflows/ci.yml
~~~

## 许可证

[Apache-2.0](./LICENSE)
