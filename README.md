# Cloudreve-mikus

> 项目原名 `cloudreve-pro`，现已更名为 Cloudreve-mikus；旧 GitHub 链接会自动重定向。

[![构建 Docker 镜像](https://github.com/mikus-loli/Cloudreve-mikus/actions/workflows/docker.yml/badge.svg?branch=main)](https://github.com/mikus-loli/Cloudreve-mikus/actions/workflows/docker.yml)
[![GHCR](https://img.shields.io/badge/GHCR-ghcr.io%2Fmikus--loli%2Fcloudreve--mikus-2496ED?logo=docker&logoColor=white)](https://github.com/mikus-loli/Cloudreve-mikus/pkgs/container/cloudreve-mikus)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

基于 [Cloudreve 4.20.0](https://github.com/cloudreve/Cloudreve) 的 **Pro 破解版** 自建网盘。官方演示站 <https://demo.cloudreve.org> 报告的版本号是 `4.20.0-pro`，本仓库用同一套开源前后端源码复现该状态（`IsPro=true` + 前端打包名 `cloudreve-frontend-pro`）；并在官方能力之上移植了 [Pan](https://github.com/mikus-loli/pan) 的全部自研 Pro 等效扩展：**百度网盘存储策略**、**多存储策略**、**活动日志**、**第三方 SSO**、**分享协同**、**积分/VAS** 与 **可用性审计修复**，另解锁了前端 4 处装饰性 Pro 门禁（负载均衡策略、「用户」自定义属性、回执/超配额邮件模板）。项目同时提供 **GHCR 镜像** 与 **GitHub Actions 自动构建**，可以直接用 Docker Compose 部署。

> Cloudreve 官方 Pro 没有单独的闭源源码仓库：演示站与官方发行版使用同一套源码，差异只在 `IsPro=true` 构建标志与前端打包名。本仓库在破解之上叠加 Pan 补丁，全部差异以补丁形式公开在 [`patches/`](patches/)。详见 [上游与许可](#上游与许可)。

## 功能

| 模块 | 说明 | 文档 |
| --- | --- | --- |
| Pro 破解 | `IsPro=true`：首页隐藏「购买 Pro」、显示 Pro 徽标，版本号报告 `4.20.0-pro`，与官方演示站一致 | [构建与开发](docs/development.md) |
| Cloudreve 4.20.0 基线 | 官方前后端、SQLite 默认数据库、文件管理、离线任务、WebDAV 等原有能力 | [构建与开发](docs/development.md) |
| 百度网盘存储策略 | 后台新增 Baidu Netdisk 策略，设备码 OAuth 授权，上传直写百度网盘，下载与 Range 代理；可选 `baidu_direct` 直链模式（默认关闭，见文档限制） | [百度网盘](docs/baidu-netdisk.md) |
| 多存储策略 | 用户组可授权多个存储策略，目录可覆盖或继承默认策略 | [多存储策略](docs/pro-multipolicy.md) |
| 活动日志 Events | `audit_logs`、后台事件列表/筛选/详情/清理、事件开关，敏感字段脱敏 | [活动日志](docs/pro-events.md) |
| 第三方 SSO | QQ Connect、Logto、OpenID Connect；PKCE、state、nonce、JWKS 验签、一次性换票码；账号绑定/解绑、OIDC/Logto `auto_create` | [SSO](docs/pro-sso.md) |
| 分享链接协同 | 文件夹分享支持匿名访客 `create` / `upload` / `modify` / `delete`，由用户组 `Escalate anonymity` 控制 | [分享协同](docs/pro-share.md) |
| 文件 ACL 与协作者 | 独立于分享链接的文件/目录权限（read/write/manage），按用户或用户组授权、最近祖先生效，`shared_with_me` 显示被授权项 | [Pro 剩余限制](docs/pro-remaining.md) |
| 积分与 VAS | 积分、礼品码、模拟支付订单、分享举报和管理后台 | [积分与 VAS](docs/pro-vas.md) |
| 支付、商店与付费分享 | 支付宝/微信/Stripe/自定义网关下单验签回调、积分购买存储与用户组产品、付费分享匿名购买、访客举报与自动隐藏/封禁 | [Pro 剩余限制](docs/pro-remaining.md) |
| 可用性审计 | 全功能 API/UI 回归修复：SSO 错误脱敏、VAS OAuth scope 与事务、金额/状态展示、可复现构建 | [可用性审计](docs/pro-audit.md) |
| Pro 功能解锁 | 负载均衡存储策略（加权子策略 + 上传分派）、「用户」类型自定义属性、回执/超配额邮件模板——原装饰性 Pro 门禁变为完整功能 | [Pro 功能解锁](docs/pro-lb-email.md) |
| 控制台更新日志 | 管理台首页显示本项目的中英文更新记录，替换上游 Giscus 公告 | [Pro 剩余限制](docs/pro-remaining.md) |
| Docker 与 CI | 多阶段镜像、Compose、健康检查、GHCR 推送、Actions 自动构建 | [部署与运维](docs/deployment.md) |

## 截图

| 活动日志 | 第三方登录 |
| --- | --- |
| ![活动日志列表](docs/ui/events/events-01-list.png) | ![第三方登录入口](docs/ui/sso/sso-05-login.png) |
| **分享协同权限** | **积分与 VAS 设置** |
| ![分享协同权限](docs/ui/share/share-dialog-folder-perm.png) | ![积分与 VAS 设置](docs/ui/vas/vas-01-admin-settings.png) |

更多截图位于 [`docs/ui/`](docs/ui)：百度策略、多策略、SSO、分享门禁、VAS 与审计修复等。

## 快速开始（Docker Compose）

要求：Docker 20.10+ 与 Compose v2，当前镜像仅构建 `linux/amd64`。

```bash
git clone https://github.com/mikus-loli/Cloudreve-mikus.git
cd Cloudreve-mikus
docker compose pull
docker compose up -d
```

打开 <http://服务器地址:5215>。**镜像不预置管理员账号**：空白数据库初始化后，第一个注册的用户会被自动提升到 Admin 组，请立刻完成注册、修改密码，并在后台关闭公开注册。

- 数据默认保存在命名卷 `cpro_data` 的 `/cloudreve/data`（含 `conf.ini`、`cloudreve.db` 与上传文件）。
- 修改端口：`CPRO_PORT=5216 docker compose up -d`。
- 本地从源码构建镜像：`docker compose up -d --build`。
- 仅使用 `docker run`：

```bash
docker run -d --name cloudreve-mikus --restart unless-stopped \
  -p 5215:5215 \
  -v cpro_data:/cloudreve/data \
  ghcr.io/mikus-loli/cloudreve-mikus:latest
```

镜像标签：`latest`（`main` 分支）、`main`、`v*`（Git tag）和 `sha-<短提交>`。GHCR 包地址：`ghcr.io/mikus-loli/cloudreve-mikus`。

> 镜像默认以非 root 用户（UID/GID 1000）运行。使用绑定挂载目录时，请先 `chown -R 1000:1000 ./data`。镜像不包含 ffmpeg、LibreOffice、vips、Aria2 等可选媒体/离线工具，相关增强请按 [部署与运维](docs/deployment.md) 自行扩展。

也可以在宿主机直接运行自定义构建的二进制：`scripts/setup.sh` 初始化数据目录后 `./run.sh` 启动，详见 [部署与运维](docs/deployment.md) 的「本机进程部署」。

## 文档

- [部署与运维](docs/deployment.md)：Compose/`docker run`、本机进程部署、首次初始化、端口与反向代理、配置覆盖、数据卷、备份恢复、升级回滚、GHCR 与 Actions。
- [构建与开发](docs/development.md)：仓库结构、Pro 破解说明、上游基线、补丁顺序、本地构建、确定性与版本信息。
- 功能实现与验证记录：[百度网盘](docs/baidu-netdisk.md)、[多存储策略](docs/pro-multipolicy.md)、[活动日志](docs/pro-events.md)、[SSO](docs/pro-sso.md)、[分享协同](docs/pro-share.md)、[积分与 VAS](docs/pro-vas.md)、[可用性审计](docs/pro-audit.md)、[Pro 功能解锁](docs/pro-lb-email.md)、[Pro 剩余限制](docs/pro-remaining.md)。

## 技术概览

- **后端**：Go 1.26.5，Cloudreve 4.20.0 源码，构建标志 `IsPro=true`；前端的生产构建通过 `assets.zip`（打包名 `cloudreve-frontend-pro`）嵌入二进制。
- **前端**：上游 `cloudreve/frontend` 的 React + Vite 应用 + Pan 功能补丁。
- **数据**：默认 SQLite（`data/cloudreve.db`）。扩展设置大多复用 JSON 字段，活动日志会通过启动迁移自动创建 `audit_logs` 表。
- **扩展数据**：多策略写入用户组设置与文件 `storage_policy_files`；分享协同权限在 `shares.props.permissions`；积分在 `users.settings.credit`；礼品码/订单/举报在 `vas_*` 设置 JSON 中。
- **镜像**：多阶段构建，从 GitHub 拉取固定上游提交、应用补丁、构建前端与后端，最终生成精简 Alpine 运行时。

## 已知限制

- 破解以 `IsPro=true` 与 `cloudreve-frontend-pro` 打包名复现官方演示站的行为；官方未发布 Pro 的独立源码仓库，若官方后续版本出现 Pro 独有实现，以 demo.cloudreve.org 对照为准。
- 前端原有 4 处静态 Pro 门禁（负载均衡策略、「用户」类型自定义属性、回执/超配额邮件模板）已在本仓库解锁为完整功能，见 [Pro 功能解锁](docs/pro-lb-email.md)；官方演示站仍将其作为装饰性 Pro 提示。
- 分享协同权限依附于分享链接；独立于分享链接的文件/目录 ACL 与指定登录用户/用户组协作者已在第二批实现，见 [Pro 剩余限制](docs/pro-remaining.md)；`shareFree`、`allowDownloadShare` 与文件夹直链等其余 Pro 语义仍保持原有锁定状态。
- 支付已支持支付宝、微信支付、Stripe 与自定义 HMAC 网关的下单/验签回调，商店积分购买存储与用户组产品、付费分享（积分或网关）已打通；未对接官方 Pro 的逐笔对账、退款与订阅计费。
- 举报已提供公开分享页的访客/登录用户举报入口，并按阈值自动隐藏分享、封禁分享者；管理员仍可查看与手动处理。
- QQ Connect 支持绑定/解绑已有账号；`Login without registration` 关闭时用户可在「个人设置 → 账号关联」绑定后登录。
- OIDC/Logto 自动建档在 `register_enabled` 或提供方 `auto_create` 开启时生效；QQ 自动建档仍由「Login without registration」控制。
- 示例数据与运维脚本不随公开仓库发布，请以 Docker 部署或本机构建为准。

## 上游与许可

本项目包含对 Cloudreve 4.20.0 的修改，属于 GPL-3.0 衍生作品，因此保留许可证并公开全部源码差异：

- 上游后端：<https://github.com/cloudreve/Cloudreve>，tag `4.20.0`，commit `4ed77c12b03fc4bba6b42cc06b941e35166aa2ad`。
- 上游前端：<https://github.com/cloudreve/frontend>，commit `092c1f54dfbead46213fc7d389283d8528779fc9`。
- 补丁位于 [`patches/`](patches/)，按「百度网盘 → 多存储策略 → 活动日志 → SSO → 分享协同 → 积分/VAS → 审计修复 → Pro 功能解锁 → Pro 剩余限制」顺序安装；前端另有 `cloudreve-4.20.0-frontend-lockfile.patch` 同步依赖锁文件（位于 pro-lb-email 前端补丁之前）。完整顺序与命令见 [构建与开发](docs/development.md)。
- 许可证：[GNU General Public License v3.0](LICENSE)。

欢迎提交 Issue / Pull Request。若使用本项目，请同时遵守上游 Cloudreve 的许可与商标使用规范。
