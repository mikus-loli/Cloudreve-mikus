# 自研 Pro 首批：多存储策略与目录存储策略切换

> 本功能是在 **Cloudreve 4.20.0 开源版** 之上自研的等效实现，不包含官方 Pro 闭源程序、官方许可证或官方商业服务。当前 `bin/cloudreve` 仍基于 4.20.0 公开源码构建（GPL-3.0），`IsPro` 保持为 `false`，不会伪装成官方 Pro 版本。首批交付范围是「一个用户组可选多个存储策略」以及「按目录覆盖/继承存储策略」；后续已叠加 [活动日志](pro-events.md)，其余 Pro 方向见文末后续范围。

## 功能概览

- **用户组可用策略多选**：管理员在「Groups → 编辑用户组 → Basic info」中为该组勾选多个可用存储策略，并指定其中一个为默认策略。新上传文件/目录优先落到目录覆盖策略，否则落到用户组默认策略。
- **目录级存储策略切换**：在「我的文件」中右键点击目录 → **Set storage policy**，可以为该目录及其后续新建的子目录选择可用策略，或选择「Inherit from parent」恢复继承。
- **继承规则**：从当前目录向上查找最近一个设置了显式策略且该策略在用户组允许列表内的目录；若不存在，则使用用户组默认策略。文件自身的存储策略在创建时固定，既有文件、既有目录内容不会自动迁移。
- **权限与作用域**：只有文件所有者可以在「My Files」中调整目录策略；共享、回收站等其它文件系统不允许设置。后端同时校验目录所有权、目录类型、`ModifyProps` 权限以及策略是否属于当前用户组的允许列表。
- **兼容旧数据**：不新增数据库表或列。沿用 `groups.storage_policy_id`（默认策略）、`groups.settings.allowed_storage_policies`（允许列表）以及文件实体已有的 `storage_policy_files` 字段（目录显式覆盖）。未配置 `allowed_storage_policies` 的旧用户组自动仅限于默认策略。

## 界面

![用户组可用存储策略多选](ui/pro/01-group-allowed-policies.png)

![目录存储策略弹窗](ui/pro/02-directory-policy-dialog.png)

![文件右键菜单入口](ui/pro/03-context-menu.png)

## API 与语义

- 用户端：
  - `GET /api/v4/file/policy?uri=cloudreve%3A%2F%2Fmy%2F...`：返回该目录的允许策略列表、用户在组内的默认策略、当前目录显式选择、生效策略以及是否来自继承。
  - `PATCH /api/v4/file/policy`：请求体 `{"uri":"cloudreve://my/path","policy_id":"<hashid>"}`；`policy_id` 为空字符串表示「继承父目录」。返回更新后的状态。
  - `policy_id` 使用 Cloudreve 现有 hashid 编码；传入不存在的策略或不在允许列表中的策略会被拒绝。
- 管理端：
  - 用户组仍通过 `storage_policy_id` 保存默认策略；`settings.allowed_storage_policies` 保存允许的策略 ID 列表。
  - 保存用户组时后端会将列表归一化：默认策略必须在允许列表中（若原列表为空则补入默认策略），其余允许策略按存在性校验后去重。
- 上传与复制：
  - 上传会话创建时由 `getPreferredPolicy` 计算策略；目录覆盖通过向上查找 `storage_policy_files` 生效。
  - 复制文件仍沿用 Cloudreve 原有逻辑使用源文件的存储策略；本次首批不改变既有文件内容策略，也不自动搬迁旧文件。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-multipolicy-backend.patch`](../patches/cloudreve-4.20.0-pro-multipolicy-backend.patch)（在百度补丁之后的增量 diff）。

- `inventory/types/types.go`：`GroupSetting.AllowedStoragePolicies []int`。
- `inventory/group.go`：`Upsert` 归一化允许策略列表并校验策略存在；按上下文加载用户组策略。
- `inventory/file.go`：新增 `FileClient.UpdateStoragePolicyID`。
- `pkg/filemanager/fs/fs.go`、`fs/dbfs/options.go`、`fs/dbfs/policy.go`：`FileOperation` 增加目录策略查询与设置接口；DBFS 实现向上继承、允许列表判定与更新。
- `pkg/filemanager/fs/dbfs/dbfs.go`：`getPreferredPolicy` 改为目录覆盖 → 组默认；上传/创建文件路径使用该结果。
- `service/explorer/directory_policy.go`：目录策略查询/更新服务与权限校验。
- `routers/controllers/file.go`、`routers/router.go`：挂载 `GET/PATCH /api/v4/file/policy`。

前端补丁：[`patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch`](../patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch)。

- `src/api/explorer.ts`、`src/api/dashboard.ts`、`src/api/api.ts`：目录策略类型与请求封装、用户组设置字段。
- `src/component/Admin/Group/EditGroup/PolicyMultiSelectionInput.tsx`、`PolicySelectionInput.tsx`、`BasicInfoSection.tsx`、`GroupSettingWrapper.tsx`：用户组多选可用策略与默认策略约束。
- `src/component/FileManager/ContextMenu/ContextMenu.tsx`、`useActionDisplayOpt.ts`、`src/component/FileManager/Dialogs/DirectoryPolicy.tsx`：文件右键「Set storage policy」菜单与目录策略弹窗。
- `public/locales/en-US/application.json`、`public/locales/zh-CN/application.json`、各自 `dashboard.json`：新增文案。

## 构建与安装

在百度扩展补丁之后按顺序应用 Pro 补丁：

```bash
cd <cloudreve-src>
git apply <repo>/patches/cloudreve-4.20.0-baidu-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch

cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-baidu-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
```

前端仍用 `NODE_OPTIONS=--max-old-space-size=4096 npm run build`，构建后把 `build/version.json` 版本写为 `4.20.0` 并重新打包为 `application/statics/assets.zip`。后端构建必须注入 `BackendVersion=4.20.0`（本次 `LastCommit=pro-dir-policy`）：

```bash
export PATH=/usr/local/go/bin:$PATH GOPATH=<gopath> GOMODCACHE=<gomodcache> GOCACHE=<gocache> GOPROXY=https://proxy.golang.org,direct
cd <cloudreve-src>
go build -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-dir-policy" -o <repo>/bin/cloudreve .
```

首批部署时的二进制为 `83,366,050` 字节，SHA-256 `22041e5ea95210221f5a9382214f09788fe6b5159f7760f0acc4d498c2853d9c`；当前最新构建已叠加活动日志补丁，见 [docs/pro-events.md](pro-events.md)。

## 验证记录（2026-12-22）

本机测试实例使用 `<test-instance>`（端口 5214）、百度 mock（端口 5299，`<cre-tools>/baidu_mock.py`）与授权后的测试百度策略（`Pro测试百度盘`，mock 凭证）。

| 项目 | 结果 |
| --- | --- |
| 后端/前端构建与检查 | 后端 `go build ./inventory ./pkg/filemanager/... ./service/explorer ./routers/controllers ./routers` 通过；前端 `NODE_OPTIONS=--max-old-space-size=4096 npm run build` 成功，`assets.zip` 788 个文件，`version.json` 4.20.0 |
| 管理端用户组多选 | 移除/加回 `Pro测试百度盘` → `allowed_storage_policies` 依次 `[1]`、`[1,2]`；默认策略切到百度 → `storage_policy_id=2`，恢复默认 → `1` |
| 目录策略继承 | `policy-a` 显式百度策略生效；切换 Inherit 后 API 返回 `inherited=true` 且生效为组默认 `Default storage policy`；切回显式后恢复；`policy-b` 显式本地策略/继承切换同样通过 |
| 目录策略上传落点 | 上传至 `policy-a` 及子目录写入百度（mock 出现 `uploads/1/policy-a/...`）；根目录文件写入本地；数据库 `files.storage_policy_files` 与预期一致 |
| 允许列表限制 | 组仅允许 `[1]` 时，根目录与子目录的目录策略只返回本地策略，原显式百度策略被忽略并回退到本地；百度上传测试文件结束后恢复 `[1,2]` |
| API 错误处理 | 非目录 URI patch 返回 `40001`；非法 hashid/未授权策略被拒绝；继承使用空 `policy_id` 成功 |
| UI 自动化（`u9_pro_ui.mjs`） | `RESULT ALL_PASS`：用户组多选/默认策略、目录弹窗显式/继承切换、保存后刷新持久化；截图 `shots-pro/pro-ui-01..09`，纳入本文三张截图 |

测试实例的 5214 服务与 5299 mock 在验证结束时仍保留（供后续 Pro 功能测试），生产实例使用独立数据。生产 `<repo>/data` 中只把 Admin、User 组的 `allowed_storage_policies` 初始化为 `[1]`，未写入任何 mock 百度策略或测试文件；生产数据库部署前已备份到 `<backup-dir>/cloudreve-pro-before-20261222.db`。

## 已知限制与后续范围

- 首批只实现多存储策略与目录策略切换；活动日志已在 [pro-events.md](pro-events.md) 中交付；后续 SSO、分享协同、积分/VAS 与举报也已分别在 [pro-sso.md](pro-sso.md)、[pro-share.md](pro-share.md)、[pro-vas.md](pro-vas.md) 中实现，当前未实现范围见 README 与 [pro-audit.md](pro-audit.md)。
- 不包含官方 Pro 的闭源功能、官方许可证、官方升级通道或下载源；没有引入新的数据库结构，因此升级/回退不需要数据迁移。
- 目录策略只影响之后新建的文件与子目录；已有文件不会改变已有存储位置，也不会触发跨存储策略移动。
- 目录策略弹窗与用户组多选只在本次新的前端构建中存在；旧静态资源不会出现该入口。
- 若未来切换 `IsPro`，开源版会要求前端静态资源版本名为 `cloudreve-frontend-pro`；本实现不通过打开 `IsPro` 来模拟官方 Pro。

## 回退

- 仅回退 Pro 首批源码：

```bash
cd <cloudreve-src>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch
cd <cloudreve-frontend>
git apply -R <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
```

- 回退二进制与数据：把 `<backup-dir>/cloudreve-baidu-4.20.0` 复制回 `bin/cloudreve`（旧 SHA-256 `b001090b626c501e4cc13b9e47d5098a0fef226d66dcf1dbfdec0a5169a0fc15`），恢复 `data/cloudreve.db` 到部署前备份；用户组 `allowed_storage_policies` 与目录显式策略字段可保留（旧版会忽略不支持的 JSON 字段与既有策略值）。
