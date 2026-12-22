# 自研 Pro 可用性审计与修复（pro-audit）

> 本批次是在 **Cloudreve 4.20.0 开源版** 之上对已交付的百度网盘、多存储策略、活动日志、SSO、分享协同和积分/VAS 功能做全量可用性检查后，按审计发现进行的修复；不包含官方 Pro 闭源程序或官方许可证，`IsPro` 保持 `false`。检查使用 API/浏览器回归测试与三路代码审计（后端、前端、门禁/证据），修复后的验证与部署记录见本文末尾。生产实例更新为 `LastCommit=pro-audit` 构建。

## 审计发现与修复

| 编号 | 优先级 | 发现 | 处理 |
| --- | --- | --- | --- |
| A1 | 高 | `service/user/sso.go` 的 SSO 失败重定向直接把 `err.Error()` 放进公开的 `sso_error` 参数；QQ token/userinfo 请求在传输错误中可能携带 token / `client_secret` URL，导致公开 URL 泄漏凭证 | 新增 `sanitizeSSOError()`，先调用 `pkg/request.RedactText()` 脱敏 URL 查询参数中的 `token/secret/signature/sign/code` 等键，再截断到 300 个 rune；nil 返回通用错误。`redirectSSOError` 统一使用该函数；新增 `service/user/sso_test.go` 覆盖 URL 凭证脱敏、超长截断与 nil |
| A2 | 中 | VAS 用户侧路由 `/api/v4/vas/*` 未声明 OAuth scope，第三方 token 只要持有任意 scope 就能调用写操作 | 每个 VAS 路由补齐 `middleware.RequiredScopes`：`GET config/credit` 需 `Finance.Read`，`POST gift-code/order/order/:id/pay/report/share/:id` 需 `Finance.Write` |
| A3 | 中 | Logto 直连登录原先发送 `direct_sign_in=true` 与独立的 `direct_sso` 参数，不符合 Logto 的 `direct_sign_in=social:<IdP>` / `sso:<connector-id>` 形式 | `service/user/sso.go` 在 `direct_sign_in` 开启时，把 `direct_sso` 原样作为参数值；无 `social:` / `sso:` 前缀时按 `sso:` 补全。设置项字段名保持不变，界面文案与文档同步 |
| A4 | 中 | 礼品码兑换与模拟订单支付原先分多次读改写 `vas_*` 设置并更新用户积分，中途失败会产生不一致状态（仅靠进程内互斥） | 两个写流程改为 `inventory.WithTx` 数据库事务，在事务内加载/保存设置并用事务客户端执行 `AddUserCredit`，失败 `Rollback`，成功 `Commit`；保留进程内互斥兼容单实例 |
| A5 | 中 | 后台订单列表和用户积分页把金额硬编码除以 100 并拼 `$`，订单状态直接显示英文 `paid/pending`；与 VAS 设置中的币种/小数位脱节 | `PaymentList.tsx` 挂载时读取 `/vas/config`，与 `CreditSetting.tsx` 一起改用 `formatPrice(mark, price, currency_unit)`（`src/util/index.ts:104`），状态使用 `vas.statusPaid/statusPending` 本地化文案（未知状态保留原值） |
| A6 | 中 | SSO 设置密钥输入框/文案沿用旧语义“留空保留”，但后端在更换 AppID / ClientID 时会清空旧 Secret，误导管理员 | 中文/英文 `ssoSecretDes`、`ssoSecretKept` 改为“留空保留当前密钥；变更 AppID / ClientID 后需重新填写”，并把 `logtoDirectSSODes` 更新为前缀规范 |
| A7 | 低 | 后台分享表单 `ShareForm.tsx` 不外显后端已返回的分享权限；类型定义缺少 `permissions` | 增加 `permissions?: string[]` 类型，并在表单内以只读 Chips 展示 `create/upload/modify/delete` 与只读提示（共用 `modals.sharePermission*` 文案）；`ShareDialog` 同时用于所有者分享弹窗和管理端的 Manage share links 编辑弹窗，权限的勾选/保存仍由 `ShareSetting.tsx` 负责 |
| A8 | 低 | 文档与验证口径存在旧描述：Events 文档声称记录响应体元数据（代码只持久化脱敏请求元数据）、SSO 文档声称 `direct_sign_in=true`+`direct_sso`、多个批次文档仍写“剩余功能未实现”，VAS 文档使用非确定性构建命令 | 修正 `docs/pro-events.md`、`docs/pro-sso.md`、`docs/pro-multipolicy.md` 的现状描述；更新 README、`docs/pro-vas.md` 的历史/当前口径并新增本文；构建步骤改为可复现打包与 `-buildvcs=false` |
| A9 | 低 | 此前前端 ZIP 直接 `zipfile.write` 带入当前时间戳，后端构建带 VCS 元数据，同一源码重复构建得到不同 SHA，README 中 pinned 值不可复现 | `application/statics/assets.zip` 使用固定 1980-01-01 时间戳、0644 外部属性、compresslevel=9、按路径排序打包；Go 使用 `-trimpath -buildvcs=false`。双次构建 SHA 一致（见下） |

> 审计中确认并保留的既有设计：QQ 仍无本地账号绑定/解绑入口（`direct_sign_in` 为真时自动创建合成邮箱账号）；真实支付网关、商店/用户组产品发放、访客举报按钮、独立文件 ACL 与文件夹直链等官方 Pro 语义仍未实现；详情见各功能文档和 README 限制说明。

## 改动文件与补丁

后端补丁：[`patches/cloudreve-4.20.0-pro-audit-backend.patch`](../patches/cloudreve-4.20.0-pro-audit-backend.patch)（9,558 字节，4 个文件，+102/-20，叠加在积分/VAS 后端补丁之后）

- `service/user/sso.go`：Logto `direct_sign_in` 前缀组装；`sanitizeSSOError` 与错误重定向脱敏。
- `service/user/sso_test.go`（新增）：脱敏/截断/nil 单元测试。
- `routers/router.go`：VAS 路由的 `Finance.Read` / `Finance.Write` scope。
- `routers/controllers/vas.go`：礼品码兑换与订单支付的数据库事务。

前端补丁：[`patches/cloudreve-4.20.0-pro-audit-frontend.patch`](../patches/cloudreve-4.20.0-pro-audit-frontend.patch)（14,289 字节，6 个文件，+77/-16，叠加在积分/VAS 前端补丁之后）

- `src/component/Admin/Vas/PaymentList.tsx`、`src/component/Pages/Setting/CreditSetting.tsx`：币种/小数位格式化、订单状态文案。
- `src/component/Admin/Share/ShareDialog/ShareForm.tsx`：只读分享权限 Chips。
- `src/api/dashboard.ts`：分享 `permissions` 类型。
- `public/locales/{zh-CN,en-US}/dashboard.json`：SSO 密钥/直连文案、分享权限、订单状态。

补丁链（后端/前端各自）从上游基线开始依次应用 7 层补丁（baidu → pro-multipolicy → pro-events → pro-sso → pro-share → pro-vas → pro-audit）后，Git tree 分别与 patchgen 的 `pro-audit-base` 完全一致（后端 `1b9391083c3d3ea2833367dce5ca3931040a1811`，前端 `4ad861c7a5e2062f8b238542e778a78850b01d7b`）；新补丁均以 `git apply --check` 验证可应用。

## 构建（可复现）

前端（`cloudreve-frontend`）：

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
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for full, arc in sorted(files):
        info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o100644 << 16
        with open(full, 'rb') as f:
            z.writestr(info, f.read())
PY
sha256sum <cloudreve-src>/application/statics/assets.zip
```

内嵌 `assets.zip`：788 个文件，17,558,871 字节，SHA-256 `f46324d5d4920c705e3feff342f9f2d6736a0793a1f2f6ea7bb526f9fd9a8776`。

后端（Go 1.26.5）：

```bash
cd <cloudreve-src>
CGO_ENABLED=0 GOCACHE=<gocache> GOMODCACHE=<gomodcache> GOPROXY=off \
  <gomodcache>/golang.org/toolchain@v0.0.1-go1.26.5.linux-amd64/bin/go build \
  -trimpath -buildvcs=false \
  -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-audit" \
  -o <cre-tools>/cloudreve-pro-audit-a .
sha256sum <cre-tools>/cloudreve-pro-audit-a
```

两次独立构建产物一致：84,111,522 字节，SHA-256 `9d68447d45bad6b260bd2a62d1a412197d9e208ff7f710ccf3f677066cc89cf2`。`scripts/setup.sh` 的 `BIN_SHA256` 与 README 已同步为此值；启动横幅为 `V4.20.0 Commit #pro-audit Pro=false`。

## 验证记录（2026-12-22）

测试实例：`<test-instance>`（`127.0.0.1:5214`），部署时备份 `bin/cloudreve.bak-audit-20261222-203652`、`data/cloudreve.db.bak-audit-20261222-203652`，后台任务 `bash-5bfa6272ec144677`。OIDC/Logto mock 位于 `5298`，百度 mock 位于 `5299`；日志与脚本位于 `<cre-tools>/`。

| 项目 | 结果 |
| --- | --- |
| 后端构建与单元测试 | `gofmt -l` 无输出；`go test ./service/user ./routers/controllers ./inventory` 通过；`go build ./...` 成功；重复构建 SHA 一致 |
| 前端 | Vite 构建成功；`npx tsc --noEmit` 仅剩仓库上游既有类型错误，修改文件无新增错误（日志 `logs/tsc_auditfix.log`） |
| API 回归 | `audit_api_test.py`、`sso_api_test.py`、`vas_api_test.py` 全部通过（`logs/*_api_postfix.log`） |
| SSO 直连参数 | 临时 API 验证：`direct_sign_in=true` 时 `direct_sso=social:google` 原样传递、`connector-123` 变为 `sso:connector-123`、`sso:corp-id` 原样传递；恢复原配置 |
| VAS scope | 创建 OAuth 客户端并授权 `openid Finance.Read`，token 调用 `GET /vas/config` 成功，`POST /vas/order` 返回 `40089 Insufficient scope: Finance.Write`；未授权 `UserInfo.Read` 访问 `/user/me` 也返回 `40089`；随后删除客户端 |
| 浏览器回归 | `u11_events_ui.mjs` `FAILED 0`（14 项）、`u12_sso_ui.mjs` `FAILED 0`、`u13_share_ui_flow.mjs` 9/0、`u13_group_share_ui.mjs` 5/0、`u14_vas_ui.mjs` 15/0（新增金额/状态断言；`logs/*_postfix.log`）；更新截图见 `docs/ui/vas/` 与 `docs/ui/audit/` |
| 审计脱敏与请求元数据 | 登录事件 metadata 为 `{request:{email,password:"***"},route,status}`，不保存响应体；VAS 事件 34/36/54/58 的 `code` 脱敏为 `***`；SSO 失败 `/session?sso_error=` 不再包含 token/secret |
| 补丁链 | 7 层前后端补丁从上游基线依次应用后 tree 一致；新补丁生成自 `pro-vas-base`（后端 `fb1104a`，前端 `23217a4`），避免误用指向 `pro-share-base` 的旧分支 |

## 生产部署与回退（2026-12-22）

- 生产仓库：`<repo>`（`0.0.0.0:5212`），停服前备份到 `<backup-dir>/`：旧二进制 `cloudreve-pro-vas-4.20.0`（84,168,866 字节，SHA-256 `4a1ee5fc…`）、SQLite 备份 `cloudreve-pro-vas-before-audit-20261222.db`（另保留一份原始副本 `cloudreve-pro-vas-before-audit-raw-*.db`）、配置 `conf-before-audit-20261222.ini`。
- 部署动作：停止旧后台任务 `bash-478cdee8f1e4480a`，安装 `cloudreve-pro-audit-a`（84,111,522 字节，SHA-256 `9d68447d…`），后台任务现为 `bash-c94e9cea47a84056`；启动日志确认 `Database schema is up to date`、`Listening to "0.0.0.0:5212"` 且无静态资源缺口警告。
- 部署后核验：`/api/v4/site/ping` 返回 `4.20.0`；首页 HTTP 200；管理员登录成功；`/vas/config` 返回 `credit_enabled=false`、渠道空；`/share?page=1&page_size=10` 为零；VAS 四键与 SSO 六键共 7 个键存在（值为默认/关闭），`audit_log_enabled_events=all`，Admin 组仍开启 `esclate_anonymity` 与 `[1]` 策略，User 组保持关闭，用户仅 admin，分享 0 条。
- 回退：停服用上述旧二进制、SQLite 备份与配置恢复。此前各批次备份（官方、百度、多策略、Events、SSO、分享、VAS）仍在同目录；测试实例部署前备份位于 `<test-instance>/bin` 与 `data`。
