# 自研 Pro 等效功能：第三方 SSO 登录（QQ Connect / Logto / OpenID Connect）

> 本功能是在 **Cloudreve 4.20.0 开源版** 之上自研的等效实现，不包含官方 Pro 闭源程序或官方许可证，`IsPro` 仍保持 `false`。本批在已有百度网盘、多存储策略与活动日志补丁链之上新增第三方登录；剩余 Pro 范围见文末。

## 功能概览

- **后台配置**：设置页「Third-party sign-in」下提供 QQ Connect、Logto、OpenID Connect (OIDC) 三组配置，原有 `Settings` 包装器统一读取、保存与脱敏。
- **登录入口**：启用且配置完整时，`/site/config/login` 返回 `sso_providers`，登录页在邮箱输入阶段与密码阶段都展示第三方登录按钮；QQ 关闭时不展示 QQ，所有提供方关闭时保持原登录页。
- **授权协议**：
  - Logto 使用标准 OIDC Discovery（`<endpoint>/oidc/.well-known/openid-configuration`，issuer 为 `<endpoint>/oidc`），支持可选 `direct_sign_in` / `direct_sso` 直连：启用后按 Logto 规范把 `direct_sso` 值作为 `direct_sign_in` 参数发送（`social:<IdP>` 或 `sso:<connector-id>`；未带前缀时按 `sso:` 处理）；
  - OIDC 使用管理员填写的 Discovery URL，支持 PKCE S256 与公共/机密客户端；
  - QQ Connect 使用 `graph.qq.com` 的 OAuth2 授权码流程，`scope=get_user_info`。
- **回调与换票**：回调在确认登录/建档后不直接把 access_token 交给前端，而是生成一次性、120 秒有效、与用户 ID 绑定的 `sso_code`；登录页再通过 `POST /api/v4/session/sso/exchange` 换取 Cloudreve 自身的 token pair。
- **自动建档**：OIDC / Logto 新用户在 `register_enabled` 开启、或该提供方配置中 `auto_create` 开启时（二者满足其一即可）自动建立无密码、默认用户组的激活账号；QQ 由「Login without registration」开关（`direct_sign_in`）控制。关闭时不创建新账号。
- **账号绑定**：SSO 登录后可在「个人设置 → 账号关联」绑定 / 解绑第三方账号。绑定把 `provider + openid`（含昵称与关联时间）写入用户的 `settings.sso_bindings`；再次 SSO 登录时按 openid 优先匹配已绑定账号，不再依赖合成邮箱或提供方邮箱。QQ 在 `direct_sign_in` 关闭且身份未绑定时登录会提示未关联账号（不建档），需先绑定。
- **安全设计**：
  - `state` 与 PKCE verifier/nonce 绑定并存入 KV，600 秒过期；`state` 同时写入 `cr_sso_state` HttpOnly + SameSite=Lax Cookie 并做常量时间校验，防 CSRF/会话固定；
  - OIDC / Logto 的 ID Token 通过 JWKS 验签（RSA ≥ 2048 / EC / EdDSA 白名单），校验 `iss`、`aud`、`exp`、`nonce`；要求 `email_verified`，无 ID Token 邮箱时读取 userinfo；
  - 回调地址固定为 `settingProvider.SiteURL` 的首个 URL + `/api/v4/session/sso/{provider}/callback`，不信任请求 Host；`redirect` 只接受站内路径，`//evil.example`、`https://evil.example` 会被清理；
  - 管理端设置读取与保存响应都回显脱敏后的配置；`*_secret` 字段置空，已有 Secret 仅在 AppID / ClientID 未变化且留空时保留，更换应用 ID 会清空旧 Secret（界面已提示修改 ID 后需重新填写）；审计日志中的 `client_secret` / `app_secret` / `sso_code` 同样记录为 `***`；
  - SSO 登录要求账号存在、激活且未封禁；已启用 2FA 的本地账号拒绝 SSO 直登并要求密码流程。

## 界面

![OIDC 配置页](ui/sso/sso-01-oidc-settings.png)

![OIDC 名称保存并回显](ui/sso/sso-02-oidc-settings-saved.png)

![Logto 配置与回调提示](ui/sso/sso-03-logto-settings.png)

![QQ Connect 配置页](ui/sso/sso-04-qq-settings.png)

![登录页第三方登录按钮](ui/sso/sso-05-login.png)

![OIDC 浏览器登录后进入首页](ui/sso/sso-06-oidc-logged-in.png)

![Logto 浏览器登录后进入首页](ui/sso/sso-07-logto-logged-in.png)

## 配置键与默认值

旧数据库启动时 `inventory/client.go` 会自动补齐以下缺失的 `settings` 行（与 `inventory/setting.go` 的 `DefaultSettings` 同步）：

| 设置键 | 默认值 | 说明 |
| --- | --- | --- |
| `logto_enabled` | `0` | 是否在登录页展示并允许 Logto |
| `logto_config` | `{"auto_create":false,"direct_sign_in":true,"display_name":"vas.sso"}` | `endpoint`、`app_id`、`app_secret`、`direct_sign_in`、`auto_create`、`direct_sso`、`display_name` |
| `oidc_enabled` | `0` | 是否展示并允许通用 OIDC |
| `oidc_config` | `{"auto_create":false,"display_name":"vas.sso"}` | `well_known_url`、`client_id`、`client_secret`（可留空，使用 PKCE 公共客户端）、`scope`、`auto_create`、`display_name` |
| `qq_login` | `0` | 是否展示并允许 QQ Connect |
| `qq_login_config` | `{"direct_sign_in":false}` | `app_id`、`app_secret`、`direct_sign_in` |

保存规则（`service/admin/site.go` 的 `logtoSettingsPreProcessor` / `oidcSettingsPreProcessor` / `qqSettingsPreProcessor`）：

- Logto 启用时必须填写 endpoint、App ID、App Secret；OIDC 启用时必须填写 Discovery URL 与 Client ID；QQ 启用时必须填写 App ID 与 App Secret；
- 三个 URL 字段（Logto endpoint、OIDC well-known URL）必须是 `http`/`https` 且不能带 query / fragment / 用户信息；
- `display_name` 最长 100 字符；留空时回退为 `vas.sso`；
- Secret 留空且应用 ID 未改变时保留数据库原值；应用 ID 改变时清空旧 Secret；
- `auto_create` 为普通布尔字段，按合并逻辑随 `direct_sign_in` 一样覆盖保存；Logto / OIDC 的自动建档取 `register_enabled` 与该开关的或，QQ 不受其影响；
- 保存/读取结果经 `sanitizeSSOSettings` 递归把所有名称包含 `secret` 的字段置空，`logto_config` / `oidc_config` / `qq_login_config` 在保存提交、`GetSettingService` 返回前以及 postprocessor 中都会执行脱敏。

## API 与登录语义

- 公开配置：`GET /api/v4/site/config/login` 的 `data.sso_providers` 返回已启用且配置完整的 `[{type, name}]`，顺序固定为 `logto` → `oidc` → `qq`，不携带任何密钥。
- 登录准备：`GET /api/v4/session/prepare?email=...` 返回 `{webauthn_enabled, password_enabled, sso_enabled, sso_providers}`；路径在 `service/user/login.go` 的 `PrepareLogin`。
- 第三方登录流程：
  1. 浏览器导航到 `GET /api/v4/session/sso/{logto|oidc|qq}/authorize?redirect=/path`；
  2. 后端校验提供方已启用、配置完整后存储 state 并 302 到提供方授权地址；
  3. 提供方回调 `GET /api/v4/session/sso/{provider}/callback`：校验 state Cookie 与 KV、换取 token、验签/取用户信息、匹配或创建账号、写入一次性 `sso_code`，再 302 到 `<siteURL>/session?sso_ticket=<code>&redirect=...`；
  4. 前端登录页把 `sso_ticket` 提交到 `POST /api/v4/session/sso/exchange`，请求体 `{"sso_code":"..."}`；后端删除一次性 Code 并签发 Cloudreve token pair（`BuiltinLoginResponse`，同时写入活动日志 `user_login`）；
  5. 任意失败重定向到 `<siteURL>/session?sso_error=<可读错误>`，登录页用 snackbar 显示。
- 账号绑定 / 解绑（登录态路由，`middleware.LoginRequired`）：
  1. `GET /api/v4/session/sso/{provider}/link` 返回 `{url}` —— 带 `bind_user_id` 的授权地址（state 中记录绑定用户），前端以 `window.location.href` 导航；
  2. 回调完成换票 / 验签后，把绑定写入当前用户 `settings.sso_bindings[provider]`（`openid`、`nickname`、`linked_at`），并先清除其他账号上同一 `provider + openid` 的旧绑定，再 302 到 `redirect || /settings` 并附带 `?sso_linked=<provider>`，个人设置页据此弹出成功提示；
  3. `DELETE /api/v4/session/sso/{provider}/binding` 清除当前用户该提供方的绑定；
  4. `GET /api/v4/user/setting` 的 `data.sso_bindings` 返回 `[{provider, openid, nickname?, linked_at}]` 供前端渲染绑定状态。
- QQ Connect 合成邮箱：`qq-<SHA-256(openid) 前 16 字节 hex>@qq-connect.invalid`；首次 `direct_sign_in=true` 登录时创建，后续按该合成邮箱匹配同一账号；绑定后按 openid 优先匹配。
- 账号规则（`resolveSSOUser`）：
  - 绑定优先：`GetBySSOBinding(provider, openid)` 命中已有账号 → 直接复用（仍走封禁 / 激活 / 2FA 检查）；
  - OIDC / Logto 使用提供方返回的邮箱；QQ 使用上述合成邮箱；
  - 已有用户：封禁 / 系统封禁 → 拒绝；未激活 → 拒绝；开启 2FA → 拒绝并要求密码登录；其余直接签发 token；
  - 无用户：`allowAutoCreate` 为假 → 拒绝；为真 → 建立无密码、激活状态、默认用户组的账号（昵称来自提供方，空则取邮箱前缀），并同步写入该次登录的绑定；
  - 并发创建同邮箱时回查已存在账号。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-sso-backend.patch`](../patches/cloudreve-4.20.0-pro-sso-backend.patch)（78,397 字节，12 个文件，+1642/-19，叠加在活动日志补丁之后）。

- `pkg/setting/sso.go`（新增）：`LogtoSetting`、`OIDCSetting`、`QQConnectSetting`、`SSOProvider` 与配置读取、`SSOProviders()` 公开描述列表、配置归一化。
- `pkg/setting/provider.go`：设置接口增加 Logto / OIDC / QQConnect / SSOProviders 方法。
- `inventory/setting.go`、`inventory/client.go`：默认设置与旧库首次启动自动补种 6 个 SSO 设置键。
- `routers/router.go`、`routers/controllers/user.go`：三条会话路由 `sso/:provider/authorize`、`sso/:provider/callback`、`sso/exchange` 与控制器。
- `service/user/sso.go`（新增）：Discovery/JWKS 校验、PKCE、state/cookie/一次性 ticket、OIDC/Logto/QQ 授权与回调、用户匹配/自动建档、错误重定向（经脱敏）、交换登录；`service/user/sso_test.go` 覆盖错误脱敏。
- `service/admin/site.go`：三个配置预处理与校验、密钥保持/清空逻辑、响应脱敏与 postprocessor。
- `service/basic/site.go`、`service/user/response.go`、`service/user/login.go`：公开登录配置 `sso_providers` 与登录准备响应字段。
- `middleware/auditlog.go`：敏感键新增 `sso_code`，SSO 换票路径归类为用户登录事件。
- 第二批（绑定与自动建档解耦）：`inventory/types/types.go`（`UserSetting.SSOBindings`、`SSOBinding`）、`inventory/user.go`（`GetBySSOBinding`）、`service/user/sso.go`（`link` / `binding` 路由逻辑、回调绑定分支、绑定优先匹配）、`service/user/response.go`（`UserSettings.SSOBindings`）、`service/admin/site.go` + `pkg/setting/sso.go` + `inventory/{setting,client}.go`（`auto_create` 键）、`routers/router.go` + `routers/controllers/user.go`（`sso/:provider/link`、`sso/:provider/binding`）。

前端补丁：[`patches/cloudreve-4.20.0-pro-sso-frontend.patch`](../patches/cloudreve-4.20.0-pro-sso-frontend.patch)（36,627 字节，14 个文件，+557/-46，叠加在活动日志前端补丁之后）。

- `src/component/Admin/Settings/UserSession/SSOSettings.tsx`：三组可折叠配置表单、回调 URL 提示、开关、空白密钥提示与校验；
- `src/component/Admin/Settings/UserSession/UserSession.tsx`：移除「Third-party sign-in」标题上的 ProChip；
- `src/component/Admin/Settings/Settings.tsx`：`SettingWrapper` 加载 SSO 与 `siteURL` 键；
- `src/component/Pages/Login/Signin/SSOLoginButtons.tsx`（新增）：按 `siteConfig.login.config.sso_providers` 渲染登录按钮；
- `PhaseCollectEmail.tsx`、`PhaseCollectPassword.tsx`、`SignIn.tsx`：登录阶段接入 SSO 按钮、`sso_ticket` 自动换票、`sso_error` snackbar，并在 OAuth 同意流程中隐藏 SSO；
- `src/api/{api,site,user}.ts`：`SSOProvider`、`SSOExchangeRequest`、`sendSSOLogin`，`SiteConfig` / `PrepareLoginResponse` 类型；
- `public/locales/{en-US,zh-CN}/{application,dashboard}.json`：新文案与 QQ 未提供绑定入口的提示。
- 第二批（绑定与自动建档解耦）：`src/component/Pages/Setting/AccountLinkingSetting.tsx`（新增，个人设置「账号关联」区块）、`ProfileSetting.tsx`（挂载）、`SSOSettings.tsx`（Logto / OIDC `auto_create` 开关、QQ 提示文案更新）、`src/api/{api,user}.ts`（`sendSSOLink`、`sendSSOUnlink`、`UserSSOBinding`）、locales 新文案（`setting.accountLinking` / `linkedAt` / `notLinked` / `unlinkConfirm`、`vas.connect` / `unlink` / `ssoLinked`、`settings.ssoAutoCreate` / `Des`）。

## 构建与安装

在前后端仓库依次应用完整补丁链（本批新增最后一行）：

```bash
cd <cloudreve-src>
git apply <repo>/patches/cloudreve-4.20.0-baidu-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-sso-backend.patch

cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-baidu-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-sso-frontend.patch
```

前端构建时先提高 Node 堆上限，构建后写回 `build/version.json`（`name=cloudreve-frontend`、`version=4.20.0`），再以 `assets/build/...` 为 ZIP 根重新打包 `application/statics/assets.zip`（本批 788 个文件，17,614,965 字节；注意不能省略 `assets/build/` 前缀，否则后端找不到 `assets/build/version.json` 与 `assets/build/index.html`）：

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

后端使用 Go 1.26.5 工具链构建，注入 `BackendVersion=4.20.0` 与 `LastCommit=pro-sso`：

```bash
cd <cloudreve-src>
CGO_ENABLED=0 GOCACHE=<gocache> GOMODCACHE=<gomodcache> GOPROXY=off \
  <gomodcache>/golang.org/toolchain@v0.0.1-go1.26.5.linux-amd64/bin/go build \
  -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-sso" \
  -o <cre-tools>/cloudreve-pro-sso .
```

本批次测试二进制（历史值；当前二进制与校验值见 README 与 [pro-audit.md](pro-audit.md)）`<cre-tools>/cloudreve-pro-sso`：`84,066,466` 字节，SHA-256 `11fa87e71d66606a56c0bd580f0b6734998f80a2ecb9905efdfede34b16691df`；当时 `scripts/setup.sh` 的 `BIN_SHA256` 同步为此值。启动横幅显示 `V4.20.0  Commit #pro-sso  Pro=false`。

## 验证记录（2026-12-22）

测试实例：`<test-instance>`（端口 5214，测试库），本地 OIDC/Logto mock `oidc_mock.py` 运行在 `127.0.0.1:5298`；QQ 使用测试配置但不开启，避免依赖外部 QQ 网络。

| 项目 | 结果 |
| --- | --- |
| 后端构建 | `gofmt` 后 Go 1.26.5 全量构建成功；启动横幅 `V4.20.0 Commit #pro-sso Pro=false` |
| 前端构建与内嵌资源 | `vite build` 成功；`assets.zip` 788 个文件、17,614,965 字节，入口均以 `assets/build/` 为根；启动日志不再出现 static 资源缺失警告，首页 200 |
| 数据库补种 | 测试实例旧库启动后自动补齐 `oidc_enabled` / `oidc_config` 与既有 logto / qq 设置；生产旧库启动后同样补齐 6 个键 |
| API 自动化（`sso_api_test.py`） | `ALL SSO API CHECKS PASSED`：mock discovery；管理员 OIDC 配置保存/脱敏/非法 URL 拒绝/空白 Secret 保留；Logto、QQ 保存与脱敏；公开 `sso_providers`、`prepare` 字段；无状态/非法 state 被拒；OIDC 管理员登录→回调→一次性 ticket→exchange→管理 API 调用；ticket 二次使用失败；不安全 `redirect=//evil.example` 被清理；OIDC 自动建档（active、默认组、无密码）、重复登录复用账号、`register_enabled=0` 阻止建档；Logto 登录；QQ authorize URL 参数与关闭后从公开清单消失 |
| 浏览器自动化（`u12_sso_ui.mjs`） | `FAILED 0`：管理员 UI 登录；设置页三组折叠项；OIDC 回调 URL/字段回显/空白密钥 placeholder；UI 修改显示名保存并公开生效，再恢复；管理 API 密钥仍为空；Logto/QQ 回调与字段；QQ 关闭；匿名登录页只显示已启用提供方；浏览器 OIDC 与 Logto 完整登录进入 `/home`；`?sso_error=` 显示 snackbar；截图 `shots-sso/sso-01..07.png` |
| 审计脱敏 | 抽查测试库最近 46 条 `audit_logs`，`metadata` 中出现测试密钥的行数为 0；SSO 换票记为 `user_login`（event 5），请求中 `sso_code` 为 `***` |
| 生产旧库升级 | `<repo>` 启动无数据库迁移报错，6 个 SSO 键已补齐并均处于关闭状态；`audit_logs` 记录正常 |

生产预览部署验证（2026-12-22）：部署前备份 Events 版二进制、数据库与配置到 `<backup-dir>/`（`cloudreve-pro-events-4.20.0`、`cloudreve-pro-events-before-sso-20261222.db`、`conf-before-sso-20261222.ini`）。已安装 SSO 二进制并启动于 `0.0.0.0:5212`；启动横幅 `V4.20.0 Commit #pro-sso Pro=false`，数据库 schema up to date，无静态资源告警。`GET /api/v4/site/ping` 返回 `4.20.0` 与 200 首页；`GET /api/v4/site/config/login` 不含 `sso_providers`（生产未配置/未启用任何第三方登录）。管理员登录 `code=0`，随后 `POST /api/v4/admin/settings` 可读到 6 个默认 SSO 键；活动日志写入 `POST /session/token` 的 `user_login` 事件，密码为 `***`。生产用户组仍仅允许本地策略 `[1]`，无 mock 账号与测试密钥。`scripts/setup.sh` SHA-256 校验通过。

## 已知限制与后续范围

- **QQ 绑定入口**：第二批已交付——「个人设置 → 账号关联」提供 QQ 及所有已启用提供方的绑定 / 解绑；QQ 身份匹配由「合成邮箱」升级为「openid 绑定优先、合成邮箱兜底」。`direct_sign_in=false` 且未绑定的 QQ 身份登录时提示未关联账号，绑定后即可登录。
- **真实 QQ 未端到端测试**：受外部网络与真实开放平台应用限制，当前只验证了 authorize URL 参数、配置保存/关闭与合成身份逻辑；上线前请用真实 QQ 应用在管理端确认 `app_id`/`app_secret`、回调 URL 与 `scope` 授权。
- **Logto direct sign-in**：`direct_sign_in` 开启且填写 `direct_sso` 时，授权 URL 会把该值作为 `direct_sign_in` 参数发送：`social:<IdP>` 原样传递，`sso:<connector-id>` 原样传递，未带前缀时补成 `sso:`。实际直连行为取决于 Logto 服务端及该第三方连接器；API 探针已验证三种参数组装，mock 仅验证普通 Logto 登录流程。
- **账号绑定/解绑**：第二批已提供用户中心绑定 / 解绑入口（见上）；OIDC/Logto 未绑定时仍通过提供方返回邮箱匹配已有用户。已有账号开启 2FA 时 SSO 直登被拒绝，需使用密码；自动创建的无密码账号后续如何设置密码沿用现有账号/找回流程，未在本批扩展。
- **未启用官网 Pro 标识**：不设置 `IsPro`，启动横幅 `Pro=false`。本批次交付时侧栏 Payments / Abuse report 入口仍显示 Pro 提示；这些入口已在后续 [pro-vas.md](pro-vas.md) 中解除并实现。
- 本批之后的分享协同、积分/VAS 与举报已在后续批次交付（见 [pro-share.md](pro-share.md)、[pro-vas.md](pro-vas.md)）；当前未实现范围见 README 与 [pro-audit.md](pro-audit.md)。

## 回退

- 仅回退 SSO 源码（在已应用全部补丁的源码树中，且尚未叠加后续补丁时）：

```bash
cd <cloudreve-src>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-sso-backend.patch
cd <cloudreve-frontend>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-sso-frontend.patch
```

- 回退二进制：恢复 Events 版 `bin/cloudreve`（`83,939,490` 字节，SHA-256 `30d1ed80a354815c8bca1179b086509b7e08f27155d0e663b53108cb34af50cb`，备份在 `<backup-dir>/cloudreve-pro-events-4.20.0`）。SSO 设置键可保留，旧版会忽略它们；如需完全回到部署前状态，可同时恢复备份数据库 `cloudreve-pro-events-before-sso-20261222.db`。
