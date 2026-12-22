# 自研 Pro 等效功能：活动日志（Events / Audit Log）

> 本功能是在 **Cloudreve 4.20.0 开源版** 之上自研的等效实现，不包含官方 Pro 闭源程序或官方许可证，`IsPro` 仍保持 `false`。首批已在多存储策略与目录策略切换的基础上交付「活动日志」；后续范围见文末。

## 功能概览

- **事件记录**：新增 `audit_logs` 表，由后端中间件在 API 请求成功后写入活动日志，记录事件类型、操作者（邮箱/昵称/ID）、客户端 IP、User-Agent、HTTP 方法与路径、以及脱敏后的请求元数据（查询参数、请求体、路由与状态；不保存响应体）。
- **事件开关**：后台设置页「Events」标签页可按事件分类/事件开关控制记录范围；写入 `settings.audit_log_enabled_events`，值为 `all`（默认）、`none` 或事件数字 ID 的 JSON 数组。
- **管理页面**：侧栏「Events」（`/admin/event`）已解锁，支持事件类型筛选、关键词搜索、分页、查看详情弹窗、批量删除、清理全部日志。
- **脱敏**：请求体与 Query/URL 中的 `password`、`token`、`secret`、`credential`、`authorization`、`private_key`、`access_key`、`api_key`、`appkey`、`signkey` 等字段在写入元数据前替换为 `***`；请求体最多读取 16 KiB。响应体仅在内存中最多缓存 4096 字节用于判断请求是否成功（`code == 0`），不写入日志。
- **既有数据兼容**：升级已有数据库时，服务启动会自动检测并创建缺少的 `audit_logs` 表，并写入默认设置 `audit_log_enabled_events=all`；不需要手工迁移已有业务表，已有文件与存储策略不受影响。

## 界面

![事件列表](ui/events/events-01-list.png)

![按操作者筛选](ui/events/events-02-filter-match.png)

![无匹配结果](ui/events/events-03-filter-empty.png)

![事件详情（脱敏后的登录请求）](ui/events/events-04-detail.png)

![事件开关设置](ui/events/events-05-settings.png)

## API 与语义

- 管理端（均要求管理员会话及对应 scope）：
  - `POST /api/v4/admin/event`：分页查询活动日志。请求体沿用 `AdminListService`：`page`（1-based）、`page_size`、`order_by`、`order_direction`、`conditions`；支持的 condition：
    - `audit_event`：逗号分隔的事件数字 ID，例如 `"7"` 或 `"5,7,15"`；
    - `audit_user_id`：数字用户 ID；
    - `audit_keyword`：匹配用户邮箱/昵称/事件、路径、IP 等文本的模糊关键词。
    - 返回 `{pagination, logs}`，每条日志含事件 ID、用户 ID 与 `user_hash_id`、邮箱、昵称、IP、UA、方法、路径、`metadata`、时间。
  - `POST /api/v4/admin/event/cleanup`：按 `{not_after?: RFC3339 时间, events?: number[]}` 清理匹配日志，返回 `{deleted: 数量}`。不传条件时删除全部日志。
  - `POST /api/v4/admin/event/batch/delete`：请求体 `{ids: number[]}`，物理删除指定日志。
- 用户端：无需新增用户 API；事件记录由中间件透明完成，普通请求响应结构不变。
- 事件开关：
  - 读取/修改后台设置使用现有 `GET/POST /api/v4/admin/settings`：
    - `POST` 请求体 `{keys: ["audit_log_enabled_events"]}` 获取当前值；
    - `PATCH` 请求体 `{settings: {"audit_log_enabled_events": "all"}}` 或 `"none"` 或 `"[5,7,15]"`（设置存储为 JSON 字符串/字符串值）；设置页会自动以数组形式读写。
- 记录时机与范围：
  - 默认只记录 `POST/PUT/PATCH/DELETE` 的 API 调用，并额外记录成功的 `GET /api/v4/share/info/*` 分享访问；
  - 只记录成功请求（HTTP 状态 < 400 且返回 JSON `code == 0`）；
  - 例外：`/api/v4/session/token`、`/api/v4/session/token/2fa` 登录失败也会记录 `user_login_failed`（匿名失败不写用户快照）；
  - 跳过 `/api/v4/admin/event` 自身以避免递归；
  - 日志写入为异步、3 秒超时，失败不阻塞主请求。
- 事件枚举与官方前端 `AuditLogType` 对应（0–61）：例如 `user_login=5`、`file_create=7`、`file_rename=8`、`entity_uploaded=10`、`entity_downloaded=11`、`move_to=14`、`delete_file=15`、`share=17`、`share_link_viewed=18`、`change_nick=46`、`webdav_account_*=31–33`、`user_changed=42`、`file_imported=55` 等。已实现的自动映射覆盖登录/2FA/刷新/OAuth、注册/邮箱激活/密码重置、文件创建/重命名/移动/上传/下载/删除/回收站/元数据/版本/导入、解压、分享创建/编辑/删除/查看、用户设置/头像/昵称/密码/2FA/Passkey、WebDAV 账户、管理员设置/用户/用户组/存储策略变更等。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-events-backend.patch`](../patches/cloudreve-4.20.0-pro-events-backend.patch)（在百度与多存储策略补丁之后的增量 diff，28 个文件，+6347/-9）。

- `ent/schema/auditlog.go` 及 `ent/` 生成代码：`AuditLog` 实体（event、user_id、user_email、user_nick、ip、user_agent、method、path、metadata、软删除时间）；`ent/schema` 重新生成。
- `inventory/types/auditlog.go`：`AuditLogEvent` 常量（0–61）。
- `inventory/auditlog.go`、`inventory/client.go`、`application/dependency/dependency.go`：`AuditLogClient` 的创建、分页查询、条件过滤、批量/条件删除；客户端初始化时检测并补齐 `audit_logs` 表，并写入默认设置。
- `inventory/setting.go`：默认键 `audit_log_enabled_events=all`。
- `middleware/auditlog.go`：响应状态包装、请求体采集与脱敏、响应成功判断（仅内存）、事件分类、异步写入；在 `routers/router.go` 的 v4 路由链中注册（`CurrentUser` 之后）。
- `service/admin/auditlog.go`、`routers/controllers/admin.go`、`routers/router.go`：管理员列表/清理/批量删除 API 与 `admin/event` 路由组。

前端补丁：[`patches/cloudreve-4.20.0-pro-events-frontend.patch`](../patches/cloudreve-4.20.0-pro-events-frontend.patch)（10 个文件，+583/-46）。

- `src/component/Admin/Event/EventList.tsx`、`src/component/Admin/AdminBundle.tsx`、`src/router/index.tsx`：活动日志管理页面与 `/admin/event` 路由。
- `src/component/Admin/Settings/Event/Events.tsx`、`src/component/Admin/Settings/Settings.tsx`：设置页事件开关，读写 `audit_log_enabled_events`。
- `src/component/Frame/NavBar/PageNavigation.tsx`：仅移除 Events 导航项的开源版 Pro 门禁（其它 Pro 入口保持锁定）。
- `src/api/dashboard.ts`、`src/api/api.ts`、`public/locales/{en-US,zh-CN}/dashboard.json`：类型、API 封装与文案。

## 构建与安装

按顺序应用全部补丁（本批之前的补丁链保持不变）：

```bash
cd <cloudreve-src>
git apply <repo>/patches/cloudreve-4.20.0-baidu-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-backend.patch

cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-baidu-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-frontend.patch
```

前端构建仍需提高 Node 堆上限，并在构建后把 `build/version.json` 版本写为 `4.20.0`、重新打包 `application/statics/assets.zip`。本次前端产物 788 个文件，打包后 `application/statics/assets.zip` 为 17,612,711 字节。后端构建注入 `BackendVersion=4.20.0` 与 `LastCommit=pro-events`：

```bash
export PATH=/usr/local/go/bin:$PATH GOPATH=<gopath> GOMODCACHE=<gomodcache> GOCACHE=<gocache> GOPROXY=https://proxy.golang.org,direct
cd <cloudreve-src>
go build -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-events" -o <cre-tools>/cloudreve-pro-events .
```

本批次测试二进制（历史值；当前二进制与校验值见 README 与 [pro-audit.md](pro-audit.md)）`<cre-tools>/cloudreve-pro-events`：`83,939,490` 字节，SHA-256 `30d1ed80a354815c8bca1179b086509b7e08f27155d0e663b53108cb34af50cb`；当时 `setup.sh` 校验值同步为此值。内嵌前端 `version.json` 为 `4.20.0`。

## 验证记录（2026-12-22）

测试实例：`<test-instance>`（端口 5214，`data/cloudreve.db` 使用生产同源测试数据，含 `Pro测试百度盘` mock 策略与目录策略测试数据）；百度开放平台 mock 运行于 `127.0.0.1:5299`。

| 项目 | 结果 |
| --- | --- |
| 后端编译 | `go build ./middleware ./inventory ./service/admin ./routers/...` 通过；全量二进制构建成功 |
| 数据库升级 | 旧库启动日志出现 `audit_logs` 缺失后自动建表（`Audit log table is missing, creating missing schema resources ... no such table: audit_logs`），服务正常启动 |
| API 登录与日志 | 登录成功写入 `user_login`（event 5），`user_hash_id` 为 `b2SZ`；错误密码写入 `user_login_failed`（event 4），无用户快照；密码在元数据中为 `***` |
| 文件/用户动作 | 创建目录/重命名/删除/更新昵称等均产生对应事件；`PATCH /user/setting` 昵称产生 event 46 并记录 `request.nick`；测试后昵称恢复为 `admin` |
| 设置开关 | `audit_log_enabled_events` 切换 `all` → `none` → `[7]` → `all` 生效；`none` 时登录与文件操作均不新增日志；`[7]` 时仅记录文件创建；设置修改本身记录为 `user_changed` |
| 事件筛选/关键词 | `conditions.audit_event="7"` 仅返回文件创建；`audit_keyword` 可命中用户/路径等；关键词不匹配时列表为空 |
| 批量清理 | API 批量删除与条件清理通过；UI 清理按钮确认后调用清理接口；清理测试数据已删除，设置恢复 `all` |
| UI 自动化（`u11_events_ui.mjs`） | `FAILED 0`：登录、列表、关键词筛选（命中/空）、事件详情（显示脱敏后的登录请求）、设置页 72 个复选框、可保存并持久化数组、恢复 `all`；截图 `shots-events/events-01..05.png` |
| 测试实例清理 | 测试期间创建的事件继续保留在测试实例中（不影响生产）；生产实例在部署前备份数据库，升级时自动建表 |

生产预览部署验证（2026-12-22）：部署前备份多策略版二进制、`data/conf.ini` 与数据库到 `<backup-dir>/`（`cloudreve-pro-multipolicy-4.20.0`、`conf-before-events-20261222.ini`、`cloudreve-pro-multipolicy-before-events-20261222.db`）。以 Events 构建启动生产实例后，日志出现 `Audit log table is missing, creating missing schema resources ... no such table: audit_logs`，随后自动建表并正常监听 `0.0.0.0:5212`；管理员登录成功写入 `user_login` 事件 5，metadata 中密码为 `***`，`user_hash_id` 为 `b2SZ`；`audit_log_enabled_events` 为 `all`，用户组只保留 `Admin/User` 的 `allowed_storage_policies=[1]`，无测试数据；公网 `http://your.domain:5212` 首页与 `/api/v4/site/ping`（版本 `4.20.0`）返回 200，`scripts/setup.sh` SHA-256 校验通过。

## 已知限制与后续范围

- 当前活动日志为自研等效实现，不是官方 Pro 闭源功能；事件枚举与官方前端 `AuditLogType` 对齐，但部分罕见事件（如 `copy_from`/`copy_to` 的细分、`set_file_permission`、`webdav_login_failed`、`thumb_generated`、`live_photo_uploaded`、`storage_added` 等）尚未接入自动触发；积分/VAS 相关事件 34/36/54/58 已在 pro-vas 批次接入。
- 目前只记录成功请求和登录失败；非 API 的内部操作（如后台定时任务、部分系统自动事件）不会写入。
- UI 的「清理全部」按钮当前会删除全部日志（API 支持按时间和事件类型筛选清理）。
- 本批之后的 SSO、分享协同、积分/VAS 与举报已在后续批次交付（见 [pro-sso.md](pro-sso.md)、[pro-share.md](pro-share.md)、[pro-vas.md](pro-vas.md)）；当前未实现范围见 README 与 [pro-audit.md](pro-audit.md)。
- 使用 `IsPro` 仍会与开源版前端静态资源名要求冲突；本实现不通过打开 `IsPro` 伪装官方 Pro。

## 回退

- 仅回退 Events 源码（在已应用全部补丁的源码树中）：

```bash
cd <cloudreve-src>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-events-backend.patch
cd <cloudreve-frontend>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-events-frontend.patch
```

- 回退二进制：恢复为多存储策略版 `bin/cloudreve`（83,366,050 字节，SHA-256 `22041e5ea95210221f5a9382214f09788fe6b5159f7760f0acc4d498c2853d9c`）。`audit_logs` 表与 `audit_log_enabled_events` 设置可保留，旧版会忽略它们。
