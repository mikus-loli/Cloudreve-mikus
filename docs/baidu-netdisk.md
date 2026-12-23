# 百度网盘存储策略

本文记录 Pan 网盘在 Cloudreve 4.20.0 基础上新增的百度网盘存储策略：配置方式、实现与安全处理、构建方法、验证证据和已知限制。

> 2026-12-22 追加：当前构建在百度补丁之后还叠加了首批自研 Pro 等效功能（用户组多策略与目录策略切换）。相关语义、补丁、构建步骤与验证见 [pro-multipolicy.md](pro-multipolicy.md)；本文的百度扩展构建步骤需要继续应用该文的 Pro 补丁。
>
> 2026-12-23 追加：百度策略支持可选的 **百度直链模式**（`baidu_direct`，默认 `false`），关闭时行为与下文默认代理模式完全一致。该功能的 `pro-remaining` 补丁增量、开关位置与限制见「下载」小节及「存储行为与限制」。

## 功能概览

- 后台「Storage Policy」新增 **Baidu Netdisk** 类型；提供专用创建向导（名称、AppKey、SecretKey、根目录、可选「Baidu direct link」），创建后自动设置：
  - `relay = true`（上传必须经 Cloudreve 中继，浏览器不持有百度凭证）
  - `dir_name_rule = uploads/{uid}/{path}`
  - `file_name_rule = {uuid}_{originname}`
  - `chunk_size = 0`（浏览器把一个文件作为单请求传给 Cloudreve，由服务端完成分片）
  - 内部代理与缩略图代理开启；根目录默认 `/apps/cloudreve`
- 设备码授权（OAuth 2.0 device code）：在策略编辑页点击 **Authorize / Re-authorize**，前端显示百度验证链接/二维码并轮询；
- 授权成功后保存 refresh token，并由 Cloudreve 凭证管理器负责 access token 获取与自动刷新；
- 上传：Cloudreve 接收上传流、写入临时文件并计算完整文件 MD5 与首个 256 KiB 分片 MD5，通过百度 `precreate` 创建分片上传，4 MiB 分片并发上传（4 并发、单片重试 3 次），最后 `create` 落盘；
- 下载（默认）：百度策略标记 `ProxyRequired`；文件通过 Cloudreve 内部签名 URL 由服务端代理下载，转发浏览器 `Range` 请求，取得 206 分段响应；302 跳转到百度 CDN 的解析也在服务端完成；
- 下载（`baidu_direct` 可选直链模式）：不标记 `ProxyRequired`，`POST /api/v4/file/url` 返回的 `url` 是百度 `method=download` 接口 302 指向的 CDN 地址，客户端直接向百度下载，Cloudreve 不中转正文；加密实体仍使用内部代理；若百度未返回 302 重定向，直链请求会报错，关闭 `baidu_direct` 即可恢复默认代理（不会静默回退）；
- 缩略图：`ThumbProxy = true`，由 Cloudreve 本地生成缩略图后作为 `._thumb` 实体上传回百度网盘；媒体元数据代理关闭（避免对远端文件执行 ffprobe）；
- 凭证管理、OAuth 状态与刷新均复用 Cloudreve 的 `credmanager` / 存储策略更新链路。

## 截图（本地 mock 百度开放平台环境下）

![选择存储策略类型](ui/baidu/01-select-provider.png)

![填写百度应用凭证与根目录](ui/baidu/02-wizard.png)

![授权成功后的策略编辑页](ui/baidu/03-authorized.png)

控制台/截图中出现的 `mock-app-key`、`mock-secret-key`、`mock_access_*`、`mock_refresh_*` 均为本地 mock 测试值，不是真实凭证。

## 配置步骤（使用自己的百度开放平台应用）

1. 登录百度开放平台，创建第三方应用并申请网盘权限，获得 `AppKey` 与 `SecretKey`。
   - 百度对第三方应用目录有约束：应用可访问的网盘路径位于 `/apps/<产品名>` 下，根目录必须填在该目录内（默认 `/apps/cloudreve`）。
2. 以管理员登录 Pan 网盘 → 后台 `Storage Policy` → 新建 → 选择 **Baidu Netdisk**。
3. 填写：
   - **Name**：策略名称；
   - **AppKey**：开放平台应用的 AppKey；
   - **SecretKey**：开放平台应用的 SecretKey；
   - **Baidu root directory**：百度网盘中用于保存 Cloudreve 文件的根目录；
   - **Baidu direct link**：可选，默认关闭；开启后该策略的下载返回百度直链。创建后也可在策略编辑页的「Download」区打开 `Baidu direct link`（开启时隐藏内部代理开关）。
4. 点击 **Create**，页面跳到该策略的编辑页；点击 **Authorize Baidu Netdisk / Re-authorize**。
5. 按弹窗中的验证链接/二维码在百度侧完成授权；Cloudreve 轮询成功后状态会变为
   `Account authorized, credential refreshed at <时间>`。
6. 保存策略。提交空 SecretKey 表示保持已保存的 SecretKey 不变；修改 AppKey 或 SecretKey 会清除旧授权并要求重新授权。
7. 在「用户组」中把该存储策略加入「Available storage policies」并设为默认策略（或配置多选，详见 [pro-multipolicy.md](pro-multipolicy.md)）；之后该组用户上传至该策略路径的文件会写入百度网盘；默认下载走 Cloudreve 内部代理，开启 `baidu_direct` 后返回百度 CDN 直链；也可以在「我的文件」中右键目录设置目录级覆盖策略。

> 根目录下的子目录（`uploads/{uid}/...`）由驱动在创建上传前自动创建；若百度侧返回目录已存在也按正常情况继续。

## 凭证与安全处理

- 存储位置（沿用 Cloudreve 存储策略表）：
  - `bucket_name` 保存 AppKey；
  - `secret_key` 保存 AppSecret；
  - `access_key` 保存百度 refresh token；
  - access token 仅保存在凭证管理器的 KV 缓存中，按过期时间刷新并回写新的 refresh token。
- **管理 API 脱敏**：对百度策略，`GET /api/v4/admin/policy/:id`、策略列表与创建/更新响应都会返回去掉 `access_key` 与 `secret_key` 的副本；前端密码框只显示「已保存，留空保持不变」提示。更新时后端若收到空 `secret_key`，会保留原有值；重名/其他更新不会清空。
- **日志脱敏**：`pkg/request` 会从 URL 查询串中脱敏 `access_token`、`refresh_token`、`client_secret` 等参数；百度驱动的传输错误同样经过文本脱敏，避免错误信息带出 token。Cloudreve 内部代理请求百度源地址时的日志只记录脱敏后的 URL。
- **默认代理模式禁止 token 出现在浏览器 URL/请求头**：百度源地址仅由服务端解析；对浏览器只暴露带签名的 Cloudreve 内部内容 URL。代理访问百度时注入 `User-Agent: pan.baidu.com` 和 `Accept-Encoding: identity`（百度 CDN/下载接口需要），不会把百度 token 透传给浏览器。
- **直链模式的边界**：开启 `baidu_direct` 后，浏览器只收到服务端解析出的百度 302 `Location`（CDN 下载地址）；带 `access_token` 的百度 API 请求 URL 仍只由服务端使用。若重定向 `Location` 的查询参数含有 `access_token`，Cloudreve 会拒绝直链并提示改用内部代理，避免把 token 暴露给客户端。直链由客户端直连百度，Cloudreve 无法在下载过程中截断或限速；URL 的有效期/权限由百度决定。
- **前端凭证输入防护**：AppKey / SecretKey 使用显式输入控件，仅接受明确的插入/粘贴/撤销/重做/删除输入事件；浏览器自动填充产生的事件会被拦截并把输入值恢复为受控值（`autocomplete="new-password"` / `off`）。SecretKey 输入框为密码类型；关闭并重新打开新建/编辑向导时不会残留未保存的密钥。已验证：自动脚本注入被拦截，先 `Input.insertText` 临时输入后离开再返回，SecretKey 恢复为空而 AppKey 保留。
- 注意：凭证仍按 Cloudreve 存储策略模型落盘在 SQLite (`data/cloudreve.db`) 中，需要像保护其他存储策略密钥一样保护数据库文件权限和备份。

## 存储行为与限制

- 上传必须经过 Cloudreve 服务端（relay）；不支持浏览器直传百度。
- 上传临时文件位于系统临时目录（`os.TempDir()`，前缀 `cloudreve-baidu-upload-*`），上传完成后删除；需要为本机临时盘预留至少单个文件的空闲空间。
- 百度第三方应用非会员分片上传：固定 4 MiB 分片，最多 2048 个分片，即单个文件上限约 8 GiB；空文件会被拒绝（「百度网盘不允许上传空文件」）。
- 每次上传会计算完整文件 MD5 与分片 MD5 用于秒传检测（`return_type == 2` 时直接完成）；分片上传 errgroup 限制 4 并发，单片最多重试 3 次，uploadid 过期会重新 precreate 重试。
- 下载（默认代理 / `baidu_direct=false`）：服务端解析 `method=download` 的 302 地址，转发 `Range`；缓存解析结果最多 30 分钟（`MaxSourceExpire`），token 失效会自动刷新并重试。
- 直链模式（`baidu_direct=true`）：`POST /file/url` 返回百度 302 的目标 CDN URL；客户端需直接访问百度 CDN。大于约 20 MB 的文件，浏览器/下载工具通常需把 `User-Agent` 设为 `pan.baidu.com`（浏览器可装 UA 插件）；加密文件仍走内部代理，无法取得 302 重定向时直链请求会报错。直链 URL 由百度签发并可能过期，重新调用 `/api/v4/file/url` 可获取新的直链；拉取 302 的过程在服务端完成。
- 文件名冲突/重名由 `file_name_rule` 中的 `{uuid}` 前缀避免；删除走百度 `filemanager` 批量接口（每批最多 100 项）。
- 缩略图需要本机可用的缩略图生成工具（例如 `ffmpeg`，本机 `/usr/bin/ffmpeg`）；缩略图生成后会上传回同一百度策略的 `._thumb` 实体。
- 设备授权依赖 `https://openapi.baidu.com/oauth/2.0` 与 `https://pan.baidu.com` 可达；若在无法访问外网的环境（例如无网络的测试容器）点击授权，会看到授权请求 TLS/网络失败提示。可在策略中覆写 `server` 为自建兼容网关，测试时使用了本地 mock。
- **未在本机验证真实百度账号**：本次开发验证使用本地 mock 百度开放平台（端到端 API、分片、刷新、删除、缩略图与 UI 流程），没有使用真实百度账号完成一次实际授权/上传；真实环境验证需用户提供新的百度开放平台应用凭证后在 `Authorize Baidu Netdisk` 流程中完成。协议细节参考百度开放平台/网盘 API 以及已有 `bdnet-imgbed`、AList 百度网盘驱动的成熟实现。

## 源码改动清单

> 以下列表仅列百度扩展补丁的内容；首批 Pro 多存储策略/目录策略的增量改动见 [pro-multipolicy.md](pro-multipolicy.md)。2026-12-23 的 `baidu_direct` 直链模式位于第二批 `pro-remaining` 补丁：后端 `inventory/types/types.go`（`BaiduDirect`）、`pkg/filemanager/driver/handler.go`（`DirectSourceProvider`）、`pkg/filemanager/driver/baidu/{baidu,client}.go`、`pkg/filemanager/manager/entitysource/entitysource.go` 及对应测试；前端 `src/api/dashboard.ts`、`DownloadSection.tsx`、`Wizards/Baidu/BaiduWizard.tsx` 与 `public/locales/{zh-CN,en-US}/dashboard.json`。

### 后端（基于 tag `4.20.0`，commit `4ed77c12b03fc4bba6b42cc06b941e35166aa2ad`）

新增：

- `pkg/filemanager/driver/baidu/baidu.go`：驱动实现（List / Put / Delete / Source / SourceHeaders / Capabilities 等）
- `pkg/filemanager/driver/baidu/upload.go`：临时文件、MD5、precreate、分片上传、秒传与 create
- `pkg/filemanager/driver/baidu/client.go`：百度 xpan API 客户端、token 刷新、目录/删除/下载地址解析
- `pkg/filemanager/driver/baidu/oauth.go`：设备码授权、token 交换与 refresh、凭据持久化
- `pkg/filemanager/driver/baidu/types.go`：数据结构与常量（4 MiB 分片、2048 分片上限、凭证键）
- `pkg/request/redact.go`：URL/文本中的 token 等敏感查询参数脱敏

修改：

- `application/application.go`：启动时初始化百度 refresh token 种子
- `inventory/types/types.go`：`PolicyTypeBaidu = "baidu"`，`PolicySetting.BaiduRoot`
- `inventory/policy.go`：百度策略更新时默认不覆盖 `AccessKey`
- `pkg/credmanager/credmanager.go`：修复凭证刷新并发查询（按键锁后重新读取并刷新）
- `pkg/filemanager/driver/handler.go`：可选 `SourceHeaderProvider` 接口
- `pkg/filemanager/manager/entitysource/entitysource.go`：代理/下载请求注入驱动源请求头，日志 URL 脱敏，`NoInternalProxy` 语义调整
- `pkg/filemanager/manager/fs.go`：注册百度驱动
- `pkg/request/request.go`：仅在无自定义 UA 时设置 Cloudreve UA；请求日志脱敏
- `routers/router.go`、`routers/controllers/admin.go`、`service/admin/policy.go`、`service/admin/response.go`：百度授权接口、状态、默认项、凭证脱敏与更新保留

### 前端（基于 `cloudreve/frontend` commit `092c1f54dfbead46213fc7d389283d8528779fc9`）

修改：

- `src/api/explorer.ts`：`PolicyType.baidu`
- `src/api/dashboard.ts`：`PolicySetting.baidu_root` 与百度授权响应类型
- `src/api/api.ts`：百度设备授权/轮询 API
- `src/component/Admin/StoragePolicy/StoragePolicySetting.tsx`：类型映射/向导入口
- `src/component/Admin/StoragePolicy/EditStoragePolicy/FormSections/BasicInfoSection.tsx`：百度 AppKey/SecretKey/根目录与授权状态区
- `src/component/Admin/StoragePolicy/EditStoragePolicy/FormSections/StorageAndUploadSection.tsx`：百度策略强制 relay、隐藏分片大小设置
- `src/component/Admin/StoragePolicy/EditStoragePolicy/StoragePolicySettingWrapper.tsx`：保存后递增刷新标记
- `src/component/Uploader/core/uploader/base.ts`：`PolicyType.baidu` 的中继策略映射
- `public/locales/en-US/dashboard.json`、`public/locales/zh-CN/dashboard.json`：新增文案

新增：

- `src/component/Admin/StoragePolicy/Wizards/Baidu/BaiduWizard.tsx`：创建向导
- `src/component/Admin/StoragePolicy/Wizards/Baidu/BaiduAuthDialog.tsx`：设备码授权弹窗及轮询
- `src/component/Admin/StoragePolicy/Wizards/Baidu/ExplicitCredentialField.tsx`：阻止浏览器自动填充的显式凭证输入框
- `src/component/Admin/StoragePolicy/EditStoragePolicy/FormSections/BaiduSignInStatus.tsx`：授权状态/重新授权
- `public/static/img/baidu.svg`：百度品牌图标

完整 diff 见仓库 `patches/cloudreve-4.20.0-baidu-backend.patch` 与 `patches/cloudreve-4.20.0-baidu-frontend.patch`；Pro 首批增量 diff 见 `patches/cloudreve-4.20.0-pro-multipolicy-backend.patch` 与 `patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch`。

## 从源码重建

本机实际使用的构建环境：Go `1.26.5`（通过 toolchain 下载；需要 `GOPATH=<gopath> GOMODCACHE=<gomodcache> GOCACHE=<gocache>`）、Node `v24.22.3`、npm `10.9.9`。

```bash
# 1. 获取基线源码
cd <cre-tools>
git clone --depth 1 --branch 4.20.0 https://github.com/cloudreve/Cloudreve.git cloudreve-src
git clone https://github.com/cloudreve/frontend.git cloudreve-frontend
cd <cloudreve-frontend>
git checkout 092c1f54dfbead46213fc7d389283d8528779fc9
cd <cloudreve-src>

# 2. 应用本仓库补丁（在各自的源码根目录执行；完整补丁顺序见 docs/development.md）
git apply <repo>/patches/cloudreve-4.20.0-baidu-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch
cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-baidu-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
# 后续 events/sso/share/vas/audit/lb-email/remaining 补丁继续按 docs/development.md 顺序应用；
# baidu_direct 开关位于 pro-remaining-backend/frontend.patch。

# 3. 构建前端（npm ci 在该 lockfile 与 peer 依赖下会失败，使用 npm install --legacy-peer-deps）
npm install --legacy-peer-deps --ignore-scripts --no-audit --no-fund
NODE_OPTIONS=--max-old-space-size=4096 npm run build

# 4. 把 build/version.json 版本改为 4.20.0 并打包到 assets.zip（Cloudreve 要求静态资源版本 == BackendVersion）
python3 - <<'PY'
import json, pathlib, zipfile
root = pathlib.Path('build')
v = root / 'version.json'
data = json.loads(v.read_text()); data['version'] = '4.20.0'
v.write_text(json.dumps(data, separators=(',', ':')))
zip_path = pathlib.Path('<cloudreve-src>/application/statics/assets.zip')
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
    for f in sorted(root.rglob('*')):
        if f.is_file():
            z.write(f, pathlib.Path('assets') / 'build' / f.relative_to(root))
PY

# 5. 构建后端；必须注入 BackendVersion=4.20.0（官方 release 也通过 ldflags 注入）
cd <cloudreve-src>
export PATH=/usr/local/go/bin:$PATH GOPATH=<gopath> GOMODCACHE=<gomodcache> GOCACHE=<gocache> GOPROXY=https://proxy.golang.org,direct
go build -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=baidu-netdisk+pro-dir-policy" -o <repo>/bin/cloudreve .
```

> 不要把前端发版生成的 `version.json`（本机为 package.json 的 `4.0.0-next`）或未注入 ldflags 的后端二进制直接使用：Cloudreve 启动时会校验静态资源版本与 `constants.BackendVersion` 是否一致；源码默认值为 `4.14.0`，因此两者都必须为 `4.20.0`。

## 验证记录（2026-12-22，2026-12-23 追加直链模式）

本机测试环境：百度扩展阶段使用 `<test-instance>`（端口 5212）；首批 Pro 多策略测试使用 `<test-instance>`（端口 5214），两者共用本地 mock 百度开放平台（`127.0.0.1:5299`、`<cre-tools>/baidu_mock.py`）。mock 用于替代真实百度接口，支持设备码、xpan 列表/创建/删除、precreate、分片上传、create、download 302、Range 与 token 过期。

| 项目 | 结果 |
| --- | --- |
| `GET /api/v4/site/ping`（最终构建） | `{"code":0,"data":"4.20.0","msg":""}` |
| 静态资源 `GET /version.json` | `{"name":"cloudreve-frontend","version":"4.20.0"}` |
| 管理员登录 | `admin@example.com` / `<admin-password>` 成功，`/home` 可访问；原示例文件仍可列出、下载 |
| 设备码授权 API 与 UI | 创建策略 → 编辑页 `Authorize` → 轮询 pending → authorized；状态显示 `Authorized` 与最近刷新时间；`Re-authorize` 可在 mock 环境下完成并关闭弹窗 |
| 管理 API 脱敏 | `GET /admin/policy/2` 不含 `access_key`/`secret_key`，保留 AppKey/根目录/settings/edges；更新时 SecretKey 留空保留原值；修改 AppKey 或 SecretKey 会清除旧 refresh token |
| 端到端上传 | 192 字节文本（policy 2，`storage_policy.id=YBuE`）：`PUT /file/upload` → `POST /file/upload/{sid}/0` 成功；mock 上出现 `uploads/1/{uuid}_baidu-baidu-e2e-0602.txt`；列表 size=192 |
| 端到端下载 | `POST /file/url` 生成 Cloudreve 内部签名 URL；`Range: bytes=0-11` 返回 `206`、`Content-Range: bytes 0-11/192`；完整下载 192 字节、MD5 一致；mock 观察到了 `User-Agent: pan.baidu.com`、`Accept-Encoding: identity`，未出现 Authorization 头 |
| token 刷新 | mock `/__expire` 清空 access token 后，百度接口返回 `errno -6` / `error_code 31045`，Cloudreve 自动刷新（`mock_access_2`、轮换 refresh token）并重试成功；服务日志无 access_token |
| 分片上传 | 9,000,000 字节文件上传成功；mock 返回 `slices=3`、分片 partseq 2/0/1，最终 create size=9,000,000；Cloudreve 列表 size 一致 |
| 删除 | `DELETE /file`（`skip_soft_delete=true`）成功；异步硬删除队列执行后 mock 文件清空 |
| 缩略图代理 | 上传现有 `photo.png` 后 `GET /file/thumb` 返回 code 0；mock 中生成 `...png._thumb` 文件，说明本地生成 + 回调上传到百度策略链路成功 |
| UI 自动化（`u8_baidu.mjs`） | policy 列表显示百度策略；新建向导显示正确字段；自动填充被拦截；关闭重开重置 SecretKey；新策略改名保存保留 SecretKey；mock 授权成功；保存重命名后仍保持授权；截图 `shots-baidu-v2/baidu-v2-01..11` |
| 后端包检查 | `go test ./pkg/filemanager/manager/entitysource ./pkg/credmanager ./pkg/filemanager/driver/baidu ./service/admin` 通过；`go test ./pkg/request` 为上游既有测试编译问题（`request_test.go` 中 `WithSlaveMeta` / `cache.Set` 与当前 API 不一致，本次未改） |
| 自研 Pro 首批复验 | 在叠加多存储策略补丁后的新二进制上复验：用户组多选/默认策略、目录策略继承与显式覆盖、上传落点、允许列表限制与 UI 自动化全部通过；详见 [pro-multipolicy.md](pro-multipolicy.md) |
| 直链模式（2026-12-23，5215） | 默认 `baidu_direct=false` 时 `/file/url` 返回内部签名 URL；启用后返回 mock CDN 的 `Location`（不含 `access_token`），客户端直连 Range 得 `206`；关闭后恢复内部签名 URL；21 项端到端断言全部通过，临时百度策略、组默认策略与上传文件已恢复/清理；详见 [pro-remaining.md](pro-remaining.md)。 |

测试策略（`百度网盘测试`、`百度UI测试`、`Pro测试百度盘` 等）只存在于测试实例的 `<test-instance>/data` 或 `<test-instance>/data`，**没有写入**部署仓库 `<repo>/data`。生产数据中仍只有原 `Default storage policy`（本地存储），并为 Admin、User 组初始化了 `allowed_storage_policies=[1]`（2026-12-23 直链测试在 5215 上临时创建的百度策略已通过 API 软删除，不会在管理列表显示）；接入真实百度账号时请按上述步骤填写自己的 AppKey/SecretKey。

## 回退

- 回退为官方 4.20.0 基线：将 `<backup-dir>/cloudreve-official-4.20.0` 复制回 `pan/bin/cloudreve`（官方 SHA-256 `a0401e7470b9ad7c9c1fa2ec2da7862046da8377b63e44a9519661104aca19d1`），并删除 `data/cloudreve.db` 中新增的百度存储策略（或恢复回退前备份的 DB）；前端静态资源随官方二进制恢复。
- 回退为旧版自研 Pan：`git switch -c pan-custom pan-custom-v1`，旧数据与二进制在 `<backup-dir>/`。
- 仅回退源码修改：`cd cloudreve-src && git apply -R <repo>/patches/cloudreve-4.20.0-baidu-backend.patch`；前端同理使用对应 patch 的 `-R`。
