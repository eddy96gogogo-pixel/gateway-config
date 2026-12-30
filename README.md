<div align="center">
  <img src="docs/assets/banner.svg" alt="Gateway Config" width="100%">

  # Gateway Config

  **APISIX 独立配置管理：页面 / JSON API / CLI · 一键同步与全量对账**

  <p>
    一个独立、开源（Apache-2.0）的网关配置管理项目：用 <strong>FastAPI + SQLite</strong> 维护项目、API Key、服务路由与限流开通，
    通过 <strong>APISIX Admin API</strong>（支持多实例地址故障转移）把配置同步到网关，并提供 Web 管理页、JSON API 与 CLI。
  </p>

  [![License](https://img.shields.io/badge/License-Apache--2.0-4f46e5.svg?style=for-the-badge)](LICENSE)
  [![Python](https://img.shields.io/badge/Python-3.12-3776ab.svg?style=for-the-badge&logo=python&logoColor=white)](requirements.txt)
  [![FastAPI](https://img.shields.io/badge/FastAPI-0.1-009688.svg?style=for-the-badge&logo=fastapi&logoColor=white)](app/main.py)
  [![SQLite](https://img.shields.io/badge/SQLite-storage-003b57.svg?style=for-the-badge&logo=sqlite&logoColor=white)](app/db.py)
  [![pytest](https://img.shields.io/badge/pytest-4_passed-0a9edc.svg?style=for-the-badge)](tests)

  <sub>个人自学项目 · 与任何公司无关 · 不含任何公司代码 / 服务 / 数据</sub>
</div>

---

## 📖 目录

- [项目简介](#-项目简介)
- [核心能力](#-核心能力)
- [界面预览](#-界面预览)
- [系统架构](#-系统架构)
- [对象映射](#-对象映射)
- [项目结构](#-项目结构)
- [快速开始](#-快速开始)
- [JSON API 与 CLI](#-json-api-与-cli)
- [测试](#-测试)
- [路线图](#-路线图)
- [许可证与声明](#-许可证与声明)

---

## 🧭 项目简介

手工用 curl 调 APISIX Admin API 配网关，项目一多就容易乱：Consumer / Credential / Route / 白名单 / 限流要分别维护，
多实例 Admin 地址还要手动切换，改完不知道网关和本地是否一致。

| 你遇到的问题 | Gateway Config 做的事 |
| --- | --- |
| 建项目、建 Key 要手工拼 Admin API 请求 | 页面 / API / CLI 建 Project、ApiKey，一键同步成 Consumer + Credential |
| 服务路由、重写、上游参数分散 | 服务管理统一维护 entry_uri / rewrite_uri / methods / 上游 host:port / service_qps |
| 开通服务要同时改白名单和项目 QPS | Subscription 保存后自动写 route whitelist + consumer gw-limit-req.rates（无开通时 __none__ 占位） |
| 多实例网关 Admin 地址切换麻烦 | AdminClient 支持多个 Admin URL，按顺序故障转移 |
| 本地改了、网关有脏配置 | sync 幂等 PUT；sync --prune 删除网关中不在本地 DB 的路由 / 上游 / Consumer |

> 本项目是个人自学的实验项目，独立实现，不依赖任何公司的代码、服务、域名或数据。
> 配套的网关运行项目：**apisix-gateway-lab** — https://github.com/eddy96gogogo-pixel/apisix-gateway-lab

---

## ✨ 核心能力

- **对象管理**：项目（Project）、API Key、服务（Route + Upstream）、开通关系（Subscription）
- **对象映射**：Project → Consumer；ApiKey → Credential；Service → Upstream + Route；Subscription → 白名单 + 项目 QPS
- **网关同步**：AdminClient（多 Admin URL 故障转移）+ 幂等 PUT + prune 全量对账
- **三种入口**：Web 管理页（/）、JSON API（/api/*）、CLI（python -m app.cli sync [--prune]）
- **零外部依赖**：SQLite 单文件存储；FastAPI 自带 Swagger UI（/docs）
- **测试**：pytest 4 项（payload 映射、__none__ 占位、同步幂等 / prune、API CRUD），使用 Fake AdminClient 不依赖真实网关
- **CI**：GitHub Actions 跑泄露审计 + pytest

---

## 🖼️ 界面预览

| 管理页面（/） | API 文档（/docs） |
| --- | --- |
| ![管理页面](docs/assets/screenshot-ui.png) | ![API 文档](docs/assets/screenshot-api.png) |

---

## 🏗️ 系统架构

~~~mermaid
flowchart LR
    U["浏览器 / curl / CLI"] --> APP["FastAPI app/main.py<br/>Web 页面 + JSON API + /healthz"]
    APP --> DB[("SQLite app/db.py<br/>projects / api_keys / services / subscriptions")]
    APP --> GW["app/gateway.py<br/>build_config() + sync(prune)"]
    GW -->|"PUT / DELETE（多 URL 故障转移）"| ADM["APISIX Admin API<br/>:9180 / :9181 / :9182"]
    ADM --> ETCD[("etcd")]
    ETCD -->|watch 热加载| APISIX["APISIX ×3<br/>LB :9080"]
~~~

**数据流**：用户在页面 / API / CLI 维护本地对象 → SQLite 落库 → 点击同步（或 CLI sync）→ build_config 生成 Consumer / Credential / Upstream / Route → AdminClient 顺序尝试 Admin 地址（故障转移）→ etcd → 所有 APISIX 实例 watch 热加载。

---

## 🔁 对象映射

| 本项目管理对象 | APISIX 对象 | 说明 |
| --- | --- | --- |
| Project | Consumer | PUT /consumers/{project_id}，挂 gw-limit-req（rates） |
| ApiKey | Credential | PUT /consumers/{project_id}/credentials/{app_id}，key-auth.key |
| Service | Upstream + Route | PUT /upstreams/up-{service_id}、PUT /routes/{service_id} |
| Subscription | 白名单 + 项目 QPS | route 的 consumer-restriction.whitelist（空用 __none__）+ consumer 的 gw-limit-req.rates |

Route 插件：key-auth（X-API-KEY, hide_credentials）→ consumer-restriction（whitelist）→ proxy-rewrite（注入 User-Id / Application-Id，可选 uri 重写）→ prometheus；service_qps>0 时追加 limit-req（服务级总闸，key=host，Redis）。

---

## 🗂️ 项目结构

~~~text
gateway_config/
├── app/
│   ├── db.py         SQLite schema + CRUD（projects / api_keys / services / subscriptions）
│   ├── gateway.py    AdminClient（多 URL 故障转移）+ build_config() + sync(prune)
│   ├── main.py       FastAPI：Web 管理页 + JSON API + /healthz
│   └── cli.py        命令行同步：python -m app.cli sync [--prune]
├── tests/
│   ├── test_gateway.py   payload 映射 / __none__ 占位 / 幂等同步 / prune
│   └── test_api.py       FastAPI CRUD + /api/sync（TestClient）
├── scripts/audit_leaks.sh
├── requirements.txt
├── run.sh
├── conftest.py
└── .github/workflows/ci.yml   audit + pytest
~~~

---

## 🚀 快速开始

~~~bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh                     # http://127.0.0.1:8000 （Web 管理页 / Swagger: /docs）
~~~

可选环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| DB_PATH | 仓库根目录 gateway_config.db | SQLite 文件路径 |
| GATEWAY_ADMIN_URLS | http://127.0.0.1:9180/apisix/admin, http://127.0.0.1:9181/apisix/admin, http://127.0.0.1:9182/apisix/admin | 多个 Admin 地址按顺序故障转移 |
| ADMIN_KEY | lab-admin-key | Admin API 的 X-API-KEY |
| GW_REDIS_HOST / GW_REDIS_PORT / GW_REDIS_DATABASE / GW_REDIS_TIMEOUT | redis / 6379 / 2 / 500 | 生成限流插件配置用的 Redis 连接参数 |

---

## 🔌 JSON API 与 CLI

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /api/state | 本地状态（projects / keys / services / subscriptions） |
| POST | /api/projects | {project_id, name} |
| DELETE | /api/projects/{pk} | 删除项目 |
| POST | /api/keys | {project_pk, app_id?, key?}（空则自动生成） |
| DELETE | /api/keys/{pk} | 删除 Key |
| POST | /api/services | {service_id, entry_uri, upstream_host, upstream_port?, rewrite_uri?, methods?, service_qps?} |
| DELETE | /api/services/{pk} | 删除服务 |
| POST | /api/subscriptions | {project_pk, service_pk, enabled, qps} |
| DELETE | /api/subscriptions/{pk} | 删除开通 |
| POST | /api/sync | {prune?: bool} → {put, delete, errors} |

CLI：

~~~bash
.venv/bin/python -m app.cli sync            # 仅 PUT 同步（幂等）
.venv/bin/python -m app.cli sync --prune    # 同步并删除网关中多余的路由 / 上游 / Consumer
~~~

---

## 🧪 测试

~~~bash
.venv/bin/pytest -q     # 4 passed
~~~

覆盖：payload 映射（Consumer rates / whitelist / rewrite / limit-req / upstream）、无开通时 __none__ 占位白名单、sync 幂等与 prune 删除、Web + JSON API CRUD 与 /api/sync。

---

## 🗺️ 路线图

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 仓库骨架、Apache-2.0、泄露审计、CI | ✅ 已完成 |
| P4 | FastAPI + SQLite 管理页 / API / CLI、Admin API 同步与 prune、pytest | ✅ 已完成 |
| 后续（可选） | 配置版本历史 / 回滚、操作审计日志、多环境（dev/staging）切换、Docker 镜像 | 规划中 |

---

## 📄 许可证与声明

- 许可证：[Apache-2.0](./LICENSE)
- 本项目为个人自学项目，独立编写，与任何公司无关，不包含任何公司代码、配置或数据。
- 通过公开的 Apache APISIX Admin API 与网关交互。
