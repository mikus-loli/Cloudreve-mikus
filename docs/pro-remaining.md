# 自研 Pro 等效功能：文件 ACL、支付网关、商店与举报联动（第二批）

> 本批在既有补丁链（百度网盘 → 多存储策略 → 活动日志 → SSO → 分享协同 → 积分/VAS → 可用性审计 → Pro 功能解锁）之上，补齐此前 README「已知限制」中列出的剩余项。`IsPro` 仍为 `true`（破解语义与官方演示站一致），但以下能力均为本仓库自研实现。

## 功能概览

- **文件/目录 ACL 与协作者**：独立于分享链接的权限模型。管理员或拥有 `manage` 权限的用户可按「用户」或「用户组」给任意文件/目录授予 `read(1)`、`write(2)`、`manage(3)` 权限；权限沿目录树继承（最近祖先优先），文件所有者天然拥有 `manage`。开启 `shared_with_me_acl` 后，被授权的用户/组可在 `shared_with_me` 看到共享给自己的文件并执行对应操作。
- **真实支付网关**：VAS 支付渠道在原有 `mock` 基础上增加 `alipay`（RSA2 签名/验签）、`weixin`（Native v3 + AES-GCM 回调解密）、`stripe`（Checkout Session）、`custom`（HMAC 回调）。下单走异步支付或同步跳转，回调验签后幂等入账。
- **商店与产品发放**：`/shop` 页面展示并购买存储容量/用户组产品，使用积分结算后立即发放：存储产品增加 `ExtraStorage`，用户组产品设置 `GroupExpire` 并切换用户组。
- **付费分享**：分享页可按 `share_price` 与 `allow_sell_shares` 展示购买入口；登录用户可用积分或网关下单，分享者按 `share_score_rate` 分成。
- **访客举报与自动处置**：提供登录/匿名访客均可提交的举报接口与分享页举报按钮；达到 `report_ban_threshold`（在 `ban_buffer_period` 窗口内）后按配置自动隐藏分享（`report_auto_hide`）和/或封禁分享者（`report_auto_ban`），并在举报记录上写入 `action`。
- **SSO 绑定与 OIDC 自动建档**：QQ/Logto/OIDC 支持登录态绑定/解绑（见 [pro-sso.md](pro-sso.md)）；OIDC/Logto 自动建档由 `register_enabled || auto_create` 控制。

## 文件 ACL 与协作者

### 权限模型

| `level` | 含义 | 授予能力 |
| --- | --- | --- |
| 1 | read | 列出目录、读取元数据、下载/预览（`ShareDownload` 等原规则不变） |
| 2 | write | read + 上传、新建、重命名、编辑元数据、删除（软删除） |
| 3 | manage | write + 管理该文件/目录 ACL（新增/修改/删除授权） |

规则：

1. 有效权限 = 文件所有者（`manage`）+ 自身直接授权 + 最近祖先的授权（用户/组取并集），沿父目录向上最多 64 层。
2. 同一主体在更深层目录上的授权覆盖上层（最近祖先优先）；未显式授权的操作仍受原有存储策略、带宽、分享与用户组权限约束。
3. 只有所有者或拥有 `manage` 权限的协作者可以修改 ACL；写权限（`write`/`manage`）允许对文件执行常规变更操作。
4. 支持按用户（`user` hashid）或用户组（`group` hashid）授权；请求必须二选一。

### API

均在 `/api/v4/file` 登录鉴权组下，写操作需要 `files.write` scope：

| 方法 | 路径 | 请求/响应 |
| --- | --- | --- |
| GET | `/api/v4/file/acl?uri=...` | 返回该文件/目录的授权列表 `[{type:"user"|"group", id:"<hashid>", name, level}]` |
| POST | `/api/v4/file/acl` | `{"uris":["cloudreve://my/..."],"grants":[{"user":"<hashid>","level":2}]}`（`group` 替代 `user`） |
| DELETE | `/api/v4/file/acl` | `{"uris":[...],"user":"<hashid>"}` 或 `"group":"<hashid>"` |

`file` 响应对象新增 `acl_level` 字段；`shared_with_me_acl` 为管理员设置项（默认 `false`），开启后 `shared_with_me` 导航显示被直接或继承授权的项。

### 数据布局

新增 ent 表 `file_permissions`（启动自动迁移，无需手工建表）：

- `permission_level`、`file_id`、`user_id`（可选）、`group_id`（可选）、`created_at`。
- 边：`file`（必需）、`user`、`group`；索引保证同一文件同一主体唯一。

### 界面

文件右键/工具栏新增权限入口（`AclEditDialog` 选择协作者与级别，`AclPanel` 展示已有授权）；后台 设置 → 文件系统 新增「Shared with me ACL」开关。相关实现：`ent/schema/file_permission.go`、`service/explorer/file_permission.go`、`routers/controllers/file.go`、`src/component/FileManager/AclPanel.tsx`、`AclEditDialog.tsx`。

## 支付网关、商店与付费分享

### 支付渠道

`vas_config.providers[]` 支持以下类型：

| 类型 | 关键字段 | 流程 |
| --- | --- | --- |
| `mock` | — | 立即成功（本地/演示用） |
| `alipay` | `app_id`、`private_key`、`public_key` | 服务端 RSA2 生成支付参数；`POST /api/v4/vas/notify/alipay` 验签后入账 |
| `weixin` | `app_id`、`merchant_id`、`api_v3_secret`、`certificate_serial`、`private_key` | Native v3 下单返回二维码；`POST /api/v4/vas/notify/weixin` 解密回调入账 |
| `stripe` | `secret_key` | 创建 Checkout Session 并跳转；回跳 `GET /api/v4/vas/order/:id/return` 查询并同步状态 |
| `custom` | `endpoint`、`custom_secret` | 跳转/请求自定义网关；`POST /api/v4/vas/notify/custom` 用 HMAC-SHA256 校验后入账 |

公开回调端点：`/api/v4/vas/notify/{alipay,weixin,custom}`、`/api/v4/vas/order/:id/return`、`GET /api/v4/vas/purchase-config`（仅返回启用的渠道投影，不含任何密钥）。

### 商店与产品

- `POST /api/v4/vas/purchase`：请求 `{product_type:"storage"|"group", product_id}`；校验 `credit_enabled` 与余额后扣积分，立即发放并记录 `paid` 订单（`product_meta` 保存 `size`、`duration`、`group_id`）。
- 存储产品：`settings.extra_storage += size`；用户组产品：`settings.group_expire = now + duration 天` 并切换到 `group_id`。
- 登录用户的订单查询：`GET /api/v4/vas/order/:id`；前端 `/shop` 页面与 `VasPayDialog` 集成。

### 付费分享

- 分享页在 `share_price > 0 && allow_sell_shares` 时显示购买入口；`POST /api/v4/share/:id/purchase`（可匿名，`anonymous_purchase` 控制）。
- 积分路径：登录且 `credit_enabled` 时扣 `share_price` 积分，创建 `product_type="share"` 的 `paid` 订单；分享者按 `share_score_rate`（0–100）获得分成（购买者即分享者时不结算）。
- 网关路径：按 `provider_id` 创建 `pending` 订单并返回支付参数；回调成功后通过 `share_id`/`owner_id` 元数据分成。
- **限制**：购买下单、扣款、分成与回执已实现；尚未实现「未购买者禁止访问/下载分享内容」的内容层付费墙，分享链接仍按原有公开/密码/过期规则可访问。

### 举报与自动处置

- `POST /api/v4/share/report/:id`：公开端点（匿名可提交），请求体 `{reason, reporter_name?, reporter_email?}`；登录用户自动记录用户 ID 与邮箱；原因 2–500 字。
- 同一分享在 `ban_buffer_period` 秒窗口内举报数达到 `report_ban_threshold` 时：
  - `report_auto_hide=true`：将分享 `expires` 设为当前时间（立即失效），记录 `action="hidden"`；
  - `report_auto_ban=true`：将分享者状态设为 `manual_banned`，记录 `action` 追加 `banned`（两者同时触发为 `hidden+banned`）。
- 分享页提供访客/登录用户举报按钮（`VasReportDialog`）；管理员仍可在 Abuse report 页面查看举报及实时分享/封禁状态并批量删除。

## 设置键

新增/扩展的键均在 `vas_config`（`POST/PATCH /api/v4/admin/settings` 保存）：

| 键 | 默认值 | 说明 |
| --- | --- | --- |
| `providers[].type` | — | `mock` / `alipay` / `weixin` / `stripe` / `custom` |
| `providers[]` 凭据 | 空 | 仅管理员配置响应可见；公开配置不投影 |
| `share_price` | 0 | 付费分享价格（积分单位） |
| `allow_sell_shares` | false | 是否允许分享者出售分享 |
| `anonymous_purchase` | false | 是否允许匿名网关购买付费分享 |
| `shop_nav_enabled` | false | 导航栏是否显示商店入口 |
| `report_ban_threshold` | 0 | 自动处置阈值（0 关闭） |
| `report_auto_hide` | false | 达阈值自动隐藏分享 |
| `report_auto_ban` | false | 达阈值自动封禁分享者 |
| `ban_buffer_period` | 864000 秒（10 天） | 举报计数窗口 |
| `storage_products[]` | [] | `{id,name,description,price,duration,size}` |
| `group_products[]` | [] | `{id,name,description,price,duration,group_id}` |

管理员设置项：`shared_with_me_acl`（默认 `false`，位于设置 → 文件系统）。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-remaining-backend.patch`](../patches/cloudreve-4.20.0-pro-remaining-backend.patch)（69 个文件，+8431/-434）。

- `ent/schema/file_permission.go` + `ent/filepermission*`：ACL 实体与生成代码；`inventory/types` 新增 `FilePermissionLevel`。
- `service/explorer/file_permission.go`：ACL 列表/设置/删除服务，最近祖先解析与继承。
- `service/explorer/*`（文件/目录/shared_with_me/上传）：接入权限检查、owner 绕过、`shared_with_me` 可见性与 `acl_level`。
- `routers/controllers/file.go`、`routers/controllers/share.go`、`routers/router.go`：`/file/acl` 路由与处理。
- `inventory/vas.go`、`inventory/types`：`VasConfig` 扩展（providers 类型、产品、举报阈值、付费分享字段）、订单 `product_meta`。
- `routers/controllers/vas.go`、`routers/controllers/vas_payment.go`：商店/付费分享/访客举报/订单查询、支付宝/微信/Stripe/custom 支付适配与回调、履约（积分/存储/用户组/分享分成）。
- `inventory/client.go`、`inventory/setting.go`、`pkg/setting/provider.go`：`shared_with_me_acl` 设置与默认值补种。
- SSO 绑定/解绑与 `auto_create` 见 [pro-sso.md](pro-sso.md)。

前端补丁：[`patches/cloudreve-4.20.0-pro-remaining-frontend.patch`](../patches/cloudreve-4.20.0-pro-remaining-frontend.patch)（52 个文件，+2363/-116）。

- `src/component/FileManager/AclPanel.tsx`、`Dialogs/AclEditDialog.tsx`、`redux/globalStateSlice.ts`、`api/explorer.ts`：ACL 管理与 API。
- `src/component/Common/VasPayDialog.tsx`、`VasReportDialog.tsx`、`VasShareBuyDialog.tsx`、`src/component/Pages/Shop.tsx`、`src/api/vas.ts`：商店、支付、举报与付费分享购买 UI。
- `src/component/FileManager/Explorer/SingleFileView.tsx`、`src/component/Frame/NavBar/*`：分享页举报/购买入口与商店导航。
- `src/component/Admin/FileSystem/Parameters/FileSystemSection.tsx`、`Admin/Settings/VAS/VAS.tsx`、`Admin/Settings/UserSession/SSOSettings.tsx`：后台设置项。
- `public/locales/*`：新增文案（ACL 仅 en-US/zh-CN 有键，其余语言回退）。

## 构建与验证

补丁在 `pro-lb-email` 之后安装（顺序见 [development.md](development.md)）。前端构建需要 `NODE_OPTIONS=--max-old-space-size=6144`，否则 Vite 在默认堆上限下可能 OOM。

本机验证（2026-12-23，5215 实例，SQLite）：

- 前端 `tsc --noEmit`：改动文件无新增错误（仓库存在上游历史类型错误）。
- 后端 `go build ./...`、`gofmt -l` 通过。
- 构建产物：二进制 `abcdf8ec4bb8250b89316f080135aa39716788b33864c82c87eda6ca7efdb180`（84,951,202 字节，`4.20.0-pro`）；内嵌 `assets.zip` `29b2df7242b94683b466c98e938481c4e1a22c22ae900e966f3b2f46c7c8151c`（17,639,256 字节，788 个文件）。
- 冒烟脚本 `scripts/smoke-batch2.py`（本机路径 `/root/workspace/cre-tools/smoke-batch2.py`）：35 项断言全部通过，覆盖 ACL 授权/继承/撤销/`shared_with_me`、支付网关（custom 回调/验签/幂等）、商店存储产品发放、付费分享下单与分成、匿名举报与自动隐藏/封禁、SSO 绑定/解绑/OIDC `auto_create`；用户组产品另经接口验证会设置 `GroupExpire` 并切换用户组。
- 验证后已清理测试数据：`vas_config` 恢复为 `credit_enabled=false`、`storage_products/group_products=[]`、`providers` 仅保留 mock、举报自动处置开关关闭、`shared_with_me_acl=false`，并移除 smoke 测试分享/用户/礼品码、订单、举报记录及测试账号的积分/额外存储。

## 旧文档中的对应限制

- [pro-share.md](pro-share.md) 原「没有实现独立于分享链接的文件/目录 ACL 或指定登录用户为协作者」已由本批实现；分享链接自身的权限语义不变。
- [pro-vas.md](pro-vas.md) 原「仅 mock 渠道 / 商店未实现 / 付费分享未实现 / 举报无公开入口与自动联动」已由本批补齐；未实现部分见该文与本文件各「限制」小节。
- [pro-sso.md](pro-sso.md) 已更新 QQ/Logto/OIDC 绑定与 `auto_create` 说明。
