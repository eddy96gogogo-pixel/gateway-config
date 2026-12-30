# Gateway Config

一个独立的、开源的网关配置管理项目：以简洁的 Web 管理页与 API 维护项目、密钥、服务路由与限流配置，并通过 Admin API 将配置同步到 Apache APISIX 网关。

> 本项目为个人学习项目，独立编写，与任何公司无关，不包含任何第三方专有代码或配置。

## 规划功能

- 项目管理（project）
- API Key 管理（credential）
- 服务/路由管理（entry_uri、路径重写、upstream、methods、服务级 QPS）
- 开通服务（路由白名单 + 项目级差异化限流）
- 一键同步与全量对账（幂等）
- Admin API 客户端支持多管理地址与失败重试

## 技术栈

- Python + FastAPI
- SQLAlchemy + SQLite
- Jinja2 简单管理页面
- APISIX Admin API

## 阶段

| 阶段 | 内容 |
|---|---|
| P0 | 仓库骨架、开源协议、泄露审计、CI |
| P4 | 完整功能实现与测试（配套 `apisix-gateway-lab` 仓库） |

## 许可证

[Apache-2.0](./LICENSE)
