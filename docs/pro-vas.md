# 自研 Pro 等效功能：积分、VAS、模拟支付与举报

> 本功能是在 **Cloudreve 4.20.0 开源版** 之上自研的等效实现，不包含官方 Pro 闭源程序或官方许可证，`IsPro` 仍保持 `false`。本批在百度网盘、多存储策略、活动日志、第三方 SSO 与分享链接协同的补丁链之上，加入「积分/VAS」用户侧页面、管理员配置页、礼品码、模拟充值订单与分享举报后台。后续可用性审计修复（金额格式、订单状态、事务、scope 与可复现构建等）见 [pro-audit.md](pro-audit.md)。

## 功能概览

- **积分与余额**：积分保存在现有 `users.settings` JSON 的 `credit` 字段（`inventory/types.UserSetting.Credit`），不新增数据库表/列；`/api/v4/user/me` 在有余额时返回 `credit`（Go 字段带 `omitempty`，0 时不返回），`/api/v4/vas/credit` 始终返回当前余额与本人订单。
- **礼品码**：管理员可在 VAS 设置页批量生成自定义前缀的充值码（数量 1–100、积分 1–1,000,000,000、前缀仅允许字母/数字/`-_`，最长 12 位）；登录用户一次性兑换，重复兑换、未知码和非法码均返回 `40001` 类参数错误。生成与兑换在进程内全局互斥锁下完成，兑换后同时更新用户积分与券状态。
- **模拟充值订单**：管理员在 `vas_config` 中配置启用的支付渠道；当前只接受 `type="mock"` 的模拟渠道，用户按积分数量创建订单并调用支付接口，立即到账并标记 `paid`。重复支付同一订单返回原结果且不会重复加积分。支付订单、金额、渠道、状态与创建/支付时间保存于 `vas_payment_orders` 设置 JSON。
- **分享举报**：任意已登录用户可对某个分享提交 2–500 字举报原因；管理员在 Abuse report 页面分页查看并批量删除。举报记录保存于 `vas_abuse_reports`。
- **管理员 VAS 配置**：后台 `Settings → VAS` 可编辑总开关、积分价格、分享者分成比例、封禁缓冲期、匿名购买、商店导航、是否允许出售分享、汇率/币种、支付渠道列表、存储产品与用户组产品列表；提供礼品码生成/搜索/删除、积分与订单、举报列表页面。
- **用户中心**：用户 `Settings → Credits` 显示余额、礼品码输入框、积分数量、可用渠道下拉框、Buy now 按钮以及最近订单摘要。
- **前后端入口解锁**：解除了 VAS 设置页、用户侧 Credits 标签页、侧栏 `Payments` 与 `Abuse report` 入口的 Pro 锁（仅限该功能入口，不改动 `IsPro`）。

## 界面

![管理员 VAS 设置](ui/vas/vas-01-admin-settings.png)

![生成礼品码对话框](ui/vas/vas-02-admin-generate-dialog.png)

![礼品码列表](ui/vas/vas-03-admin-giftcodes.png)

![用户积分与兑换页面](ui/vas/vas-04-user-credit.png)

![模拟支付到账后的积分页面](ui/vas/vas-05-user-credit-after-buy.png)

![管理员订单列表](ui/vas/vas-06-admin-orders.png)

![管理员举报列表](ui/vas/vas-07-admin-abuse.png)

以上截图来自本地测试实例（使用 `Mock Pay` 渠道）；生产部署后默认不开启积分系统，默认渠道/订单/消息均为空。

## 设置键与数据布局

不新增 ent 表或数据库列，全部复用现有 `settings` 文本表与 `users.settings` JSON：

| 键 | 初始值/结构 | 说明 |
| --- | --- | --- |
| `vas_config` | JSON，`credit_enabled=false`、`credit_price=100`、`share_score_rate=80`、`ban_buffer_period=864000`、`credit_price_ratio=100`、`currency_code=USD`、`currency_symbol=$`、`currency_unit=100`、`providers/storage_products/group_products=[]` | 管理端 VAS 设置；公开 `/vas/config` 只返回启用的渠道，不包含任何凭证字段（当前模型本身也没有凭据字段） |
| `vas_gift_codes` | JSON 数组 | 礼品码（Code、Type=`points`、Amount、Used、UsedBy、UsedAt、CreatedAt 等） |
| `vas_payment_orders` | JSON 数组 | 充值订单（TradeNo 以 `VAS` 开头、用户、渠道、积分、金额、币种、状态、时间等） |
| `vas_abuse_reports` | JSON 数组 | 分享举报（ShareID、FolderPath、Reporter、Reason、CreatedAt） |
| `users.settings.credit` | 整数（缺省按 0） | 当前积分 |

首次启动会通过 `inventory/client.go` 的设置补种逻辑向旧库补入四个 `vas_*` 键（不依赖 schema 迁移）；`inventory/setting.go` 的默认设置列表也包含它们，供全新数据库初始化使用。管理员保存 `vas_config` 经由标准 `PATCH /api/v4/admin/settings` 的预处理器校验并记录修改后的 JSON。

> 进程级互斥锁只能保证单个 Cloudreve 实例内部的读改写原子性；若将来横向部署多实例，应把 `vas_*` JSON 迁移到数据库事务/独立表。

## API

### 管理员

所有管理员接口位于 `/api/v4/admin` 鉴权组下，写操作需管理员会话及 `admin.write` scope：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v4/admin/vas/gift-codes` | 礼品码分页列表，支持 `page`、`page_size`、`keyword` |
| POST | `/api/v4/admin/vas/gift-codes` | 生成礼品码；请求体 `{count, amount, prefix}` |
| POST | `/api/v4/admin/vas/gift-codes/batch/delete` | 批量删除；请求体 `{ids: [...]}` |
| GET | `/api/v4/admin/vas/orders` | 充值订单分页列表 |
| POST | `/api/v4/admin/vas/orders/batch/delete` | 批量删除订单 |
| GET | `/api/v4/admin/vas/reports` | 举报分页列表 |
| POST | `/api/v4/admin/vas/reports/batch/delete` | 批量删除举报 |

配置本身继续使用既有 `POST /api/v4/admin/settings`（读取）与 `PATCH /api/v4/admin/settings`（保存），键为 `vas_config`。

### 已登录用户

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v4/vas/config` | 当前公开 VAS 配置（积分开关、价格、可用渠道、产品配置等） |
| GET | `/api/v4/vas/credit` | 当前积分余额、本人订单列表 |
| POST | `/api/v4/vas/gift-code` | 兑换礼品码；请求体 `{code}` |
| POST | `/api/v4/vas/order` | 创建充值订单；请求体 `{provider_id, credits}`，积分范围 1–1,000,000 |
| POST | `/api/v4/vas/order/:id/pay` | 模拟支付订单，仅本人订单；重复调用幂等 |
| POST | `/api/v4/vas/report/share/:id` | 举报分享；`:id` 为 hashid 分享 ID，请求体 `{reason}` |

错误示例：未启用积分/开关未开启、渠道不可用、非 mock 渠道、余额不足、未知/已使用礼品码、举报原因长度不符等分别返回 `40001`/`40019`/`400` 系列业务错误；管理员未登录访问用户接口返回未授权或 `40004` 类错误。所有接口响应结构为 `{code,data,msg}`。

## 权限、安全与审计

- 管理员写接口受 `middleware.RequiredScopes(types.ScopeAdminWrite)` 保护；用户侧接口要求有效登录会话（`currentVasUser` 拒绝匿名用户）。
- 礼品码采用 `crypto/rand` 生成、忽略大小写比较、保存/查询全程去重；兑换、订单创建/支付、礼品码批量生成在 `vasStoreMu` 锁内完成，防止并发重复使用。
- 充值订单只允许创建者本人支付；重复支付直接返回已支付订单与当前余额，不重复入账。
- 分享举报使用 hashid 校验与分享存在性查询；举报列表与删除需要管理员权限，不暴露举报人邮箱之外的其他用户敏感信息。
- **审计日志**：活动日志中间件新增 VAS 事件映射——`POST /vas/order` 记录 `PaymentCreated=34`，`POST /vas/order/:id/pay` 记录 `PaymentPaid=36`，`POST /vas/gift-code` 记录 `RedeemGiftCode=54`，`POST /vas/report/share/:id` 记录 `ReportAbuse=58`。请求体中的 `code` 字段随 `sensitiveAuditKey` 新增的 `"code"` 被替换为 `***`；已验证新产生的兑换日志中礼品码不再以明文出现。
- 管理员设置响应沿用现有 SSO/策略响应的脱敏逻辑；VAS 模型不含密码/密钥字段。生产部署后不启用 credit、无渠道、无测试订单/礼品码/举报。

## 当前范围与限制

1. **支付渠道**：已在第二批增加 `alipay`、`weixin`、`stripe`、`custom` 网关（`mock` 仍保留用于本地验证），实现下单、回调验签与幂等入账；未实现逐笔对账与退款，见 [pro-remaining.md](pro-remaining.md)。
2. `storage_products`、`group_products` 已在第二批实现 `/shop` 商店与积分购买发放（容量/用户组时效），见 [pro-remaining.md](pro-remaining.md)。
3. `allow_sell_shares`、`anonymous_purchase`、`shop_nav_enabled`、`share_score_rate`、`ban_buffer_period` 均已在第二批接入付费分享、匿名购买、商店导航与分成结算；付费分享尚未实现内容层付费墙（未购买者仍可按原分享规则访问）。
4. 举报已在第二批增加公开分享页访客/登录用户举报入口，并实现按阈值自动隐藏分享、封禁分享者。
5. 独立的文件/目录 ACL 已在第二批实现（见 [pro-remaining.md](pro-remaining.md)）；用户组 `shareFree`、`allowDownloadShare` 等 Pro 开关仍保持原有锁定状态。
6. 本实现不启用 `IsPro`，不下载或分发官方闭源 Pro。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-vas-backend.patch`](../patches/cloudreve-4.20.0-pro-vas-backend.patch)（35,411 字节，8 个文件，+1000/-1，叠加在分享协同后端补丁之后）。

- `inventory/types/types.go`：`UserSetting` 新增 `Credit int`。
- `inventory/vas.go`（新增）：VAS 配置/礼品码/订单/举报的数据结构，默认值，JSON 存储读写，`LockVasStore`，随机券码、ID 分配与原子加减积分 `AddUserCredit`。
- `inventory/setting.go`、`inventory/client.go`：默认设置与旧库启动补种四个 `vas_*` 键。
- `routers/controllers/vas.go`（新增）：用户侧与管理员侧的配置/礼品码/订单/举报控制器；校验、分页与错误响应。
- `routers/router.go`：`/api/v4/admin/vas/*` 与 `/api/v4/vas/*` 路由注册（举报路由位于已认证 VAS 组，避免与 `share` 路由冲突）。
- `service/user/response.go`：用户响应新增 `credit`。
- `middleware/auditlog.go`：四类 VAS 事件的路径分类与 `code` 字段脱敏。

前端补丁：[`patches/cloudreve-4.20.0-pro-vas-frontend.patch`](../patches/cloudreve-4.20.0-pro-vas-frontend.patch)（69,830 字节，16 个文件，+1242/-216，叠加在分享协同前端补丁之后）。

- `src/api/vas.ts`（新增）：VAS 配置/礼品码/订单/举报 API 与类型；`src/api/user.ts` 增加 `credit`。
- `src/component/Admin/Settings/VAS/VAS.tsx`：设置页 VAS 表单（积分、比例、币种、渠道列表、产品列表与各开关）并提交 `vas_config`。
- `src/component/Admin/Settings/VAS/GiftCodes.tsx`：礼品码列表、搜索、生成对话框、批量删除。
- `src/component/Admin/Vas/PaymentList.tsx`、`AbuseReportList.tsx`：订单与举报管理页。
- `src/component/Pages/Setting/CreditSetting.tsx`、`Setting.tsx`：用户中心 Credits 标签页与兑换/购买订单流。
- `src/component/Admin/AdminBundle.tsx`、`src/router/index.tsx`、`src/component/Frame/NavBar/PageNavigation.tsx`：挂载 `/admin/payment`、`/admin/abuse` 页面并解除 VAS 设置/入口与用户 Credits 的 Pro 锁。
- `public/locales/{en-US,zh-CN}/{dashboard,application}.json`：VAS 设置、礼品码、订单、举报与用户页面文案。

## 构建与安装

在已有百度 → 多存储策略 → 活动日志 → SSO → 分享协同补丁链上继续追加本批（前后端各多应用一份 `pro-vas` 补丁）：

```bash
cd <cloudreve-src>
git apply <repo>/patches/cloudreve-4.20.0-pro-vas-backend.patch

cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-pro-vas-frontend.patch
```

本批次前端重新构建并打包内嵌 `assets.zip`（788 个文件，17,620,263 字节，ZIP 根为 `assets/build/...`）。以下为 VAS 批次历史命令；可复现打包（固定时间戳）、`-buildvcs=false` 以及当前哈希见 [pro-audit.md](pro-audit.md) 与 README：

```bash
cd <cloudreve-frontend>
NODE_OPTIONS=--max-old-space-size=4096 npm run build
printf '%s' '{"name":"cloudreve-frontend","version":"4.20.0"}' > build/version.json
python3 - <<'PY'
import os, zipfile
build = '<cloudreve-frontend>/build'
out = '<cloudreve-src>/application/statics/assets.zip'
files = []
for d, _, names in os.walk(build):
    for n in names:
        full = os.path.join(d, n)
        files.append((full, os.path.join('assets', 'build', os.path.relpath(full, build))))
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for full, arc in sorted(files):
        z.write(full, arc)
PY
```

后端使用 Go 1.26.5 工具链构建，注入 `BackendVersion=4.20.0` 与 `LastCommit=pro-vas`：

```bash
cd <cloudreve-src>
CGO_ENABLED=0 GOCACHE=<gocache> GOMODCACHE=<gomodcache> GOPROXY=off \
  <gomodcache>/golang.org/toolchain@v0.0.1-go1.26.5.linux-amd64/bin/go build \
  -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-vas" \
  -o <cre-tools>/cloudreve-pro-vas .
```

本批次二进制 `<cre-tools>/cloudreve-pro-vas`（历史值；当前见 [pro-audit.md](pro-audit.md)）：`84,168,866` 字节，SHA-256

```text
4a1ee5fcba97edd329c953831f8878bb80d9660674aa9de5ce4908cc5b298dd7
```

当时 `scripts/setup.sh` 的 `BIN_SHA256` 已同步为此值；启动横幅显示 `V4.20.0 Commit #pro-vas Pro=false`。

## 验证记录（VAS 批次，2026-12-22）

测试实例：`<test-instance>`（端口 `127.0.0.1:5214`，测试库）；本批次后台任务 `bash-70934d6699674531`，二进制与生产候选一致（SHA-256 `4a1ee5fc…`）。后续审计批次的最终验证见 [pro-audit.md](pro-audit.md)。测试脚本与日志位于 `<cre-tools>/`（`u14_vas_ui.mjs`、`vas_api_test.py`、`logs/`），截图位于 `shots-vas/` 并已复制到 `docs/ui/vas/`。

| 项目 | 结果 |
| --- | --- |
| 后端构建 | `gofmt` 后 Go 1.26.5 构建成功；启动横幅 `V4.20.0 Commit #pro-vas Pro=false`；无 schema 迁移错误、无静态资源缺口警告 |
| 前端构建与类型检查 | Vite 构建成功（788 个资源、17,620,263 字节 zip、版本 JSON `4.20.0`）；`tsc --noEmit` 仍为仓库原有基线错误（本批新增/修改文件无新增错误；唯一命中 `src/api/api.ts` 的未使用变量为既有代码） |
| API：管理员/用户主流程 | `vas_api_test.py` 全部 21 项通过：配置读取、开启积分与 mock 渠道、公开配置、生成礼品码、兑换成功/重复兑换拒绝、创建订单、模拟支付、重复支付幂等、`me` 返回积分（余额非 0 时）、`/vas/credit` 订单、管理员订单列表、`/share` 分页列表、举报创建/列表/删除/短原因拒绝、删除测试订单与礼品码 |
| API：最终余额与状态 | 测试实例累计余额验证到 246；测试结束前删除测试订单与当次礼品码；Admin 组保持在测试期间开启 `esclate_anonymity`（生产首次部署后由管理员 API 开启，见下） |
| 浏览器：VAS 全流程 | `u14_vas_ui.mjs` 13 PASS / 0 FAIL：VAS 设置页加载、保存 `Allow selling shares` 并恢复、生成礼品码对话框与表格、用户 Credits 页兑换 +25、模拟支付 +5、管理员 Payments 页显示订单与金额、Abuse 页显示举报；期间发现并修复 PaymentList 页头误用 `nav.orders` 的问题；截图 `shots-vas/vas-01..07.png` |
| 审计与脱敏 | admin API 查询确认事件 34/36/54/58 已记录；`sensitiveAuditKey` 加入 `code` 后重建并重启测试实例，验证新写入的礼品码兑换审计中 `code` 为 `***` |
| 补丁统计 | 后端 `pro-vas-backend.patch`：35,411 字节，8 文件 +1000/-1；前端 `pro-vas-frontend.patch`：69,830 字节，16 文件 +1242/-216；两份补丁基于 `pro-share-base` 生成，`git apply --check` 通过 |

## 生产部署与回退（VAS 批次，2026-12-22）

- 以下为 VAS 批次部署历史；当前生产已升级到可用性审计构建（见 [pro-audit.md](pro-audit.md) 与 README）。
- 生产仓库：`<repo>`（`0.0.0.0:5212`）。部署前备份到 `<backup-dir>/`：旧二进制 `cloudreve-pro-share-4.20.0`（84,070,562 字节，SHA-256 `b058370b…`）、停服后的数据库备份 `cloudreve-pro-share-before-vas-20261222.db`、配置备份 `conf-before-vas-20261222.ini`。
- 部署动作：停止旧后台任务 `bash-0bda03c644dc40e5`，安装 `cloudreve-pro-vas`（84,168,866 字节，SHA-256 `4a1ee5fc…`），后台任务 `bash-478cdee8f1e4480a` 启动；启动日志确认 `V4.20.0 Commit #pro-vas Pro=false`、SQLite schema 已是最新、监听 5212。
- 部署后核验：`/api/v4/site/ping` 返回 `4.20.0`；首页 200；管理员登录成功；`/vas/config` 返回 `credit_enabled=false`、`providers=[]`；管理员订单/礼品码/举报均为 0 条；`vas_config`、`vas_gift_codes`、`vas_payment_orders`、`vas_abuse_reports` 及 SSO 六键已在生产库补齐，SSO/积分默认关闭，活动日志开关仍为 `all`；Admin 组仍开启分享权限，User/Anonymous 未开启；生产库 0 个分享、仅 admin 用户，无任何测试 VAS 数据。
- 回退：停服后用上述备份二进制、SQLite 数据库与配置恢复；测试实例的部署前备份位于 `<test-instance>/bin` 与 `data`（`cloudreve.bak-vas2-*`、`cloudreve.bak-vasfinal-*` 等）。
