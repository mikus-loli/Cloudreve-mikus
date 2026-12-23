# 自研 Pro 等效功能：分享链接协同与分享权限管理

> 本功能是在 **Cloudreve 4.20.0 开源版** 之上自研的等效实现，不包含官方 Pro 闭源程序或官方许可证，`IsPro` 仍保持 `false`。本批在已有百度网盘、多存储策略、活动日志与第三方 SSO 补丁链之上，为文件夹分享链接增加匿名访客协同权限，并提供用户组级 `Escalate anonymity` 开关。

## 功能概览

- **分享链接协同**：文件夹分享链接可授予访客四类写权限：新建文件夹/文件、上传文件、重命名与编辑元数据、删除文件。权限保存在 `shares.props` JSON 的 `permissions` 中，不新增数据库表/列。
- **服务端强制执行**：匿名访客操作前由 DBFS 的 `shareNavigator` 按分享权限动态计算能力；不拥有相应权限的写操作返回 `403 Not supported action`。只读分享、单文件分享与无权限分享保持原行为。
- **组级开关 `Escalate anonymity`**：用户组设置 `esclate_anonymity` 控制是否允许该组用户为分享新增写权限。关闭后仍可保留或撤销既有权限，但不能新增；新建分享弹窗会显示橙色提示并禁用未授权的复选框。
- **界面接入**：创建/编辑分享弹窗新增 `Share link collaboration` 折叠区；用户组 Share 设置中的开关解除 Pro 锁；匿名分享页的 New/右键菜单、多选工具栏按能力显示操作。
- **接口返回**：分享详情、分享列表与公开 `share/info` 响应包含 `permissions`，供访客前端与分享所有者界面判断。

## 界面

![分享链接协同权限选择](ui/share/share-dialog-folder-perm.png)

![匿名访客在授权目录内新建文件夹](ui/share/share-ui-created.png)

连接分享的只读访客菜单（不显示 New）：

![无权限分享访客界面](ui/share/share-ui-noperm.png)

组关闭 `Escalate anonymity` 时，新建分享弹窗的提示与禁用的权限项：

![新建分享时组开关关闭](ui/share/share-gate-new-disabled.png)

编辑已有分享时，已授权权限仍可保存/撤销，未授权权限禁用：

![编辑已有分享保留或撤销权限](ui/share/share-gate-edit-disabled.png)

用户组设置中的 `Escalate anonymity` 开关：

![用户组 Escalate anonymity 设置](ui/share/share-group-escalate-section.png)

更多截图：[新建分享弹窗](ui/share/share-dialog-folder.png)、[授权目录菜单](ui/share/share-ui-permission-specific.png)、[重命名后](ui/share/share-ui-renamed.png)、[删除后](ui/share/share-ui-deleted.png)、[匿名页菜单](ui/share/menu-new.png)、[撤销删除权限后的编辑页](ui/share/share-gate-revoke.png)。

## 权限模型与语义

| API 权限值 | 弹窗选项 | 授予的 DBFS 写能力 |
| --- | --- | --- |
| `create` | Create folders | `CreateFile` |
| `upload` | Upload files | `UploadFile` |
| `modify` | Rename files and edit metadata | `RenameFile` + `UpdateMetadata` |
| `delete` | Delete files | `SoftDelete` |

规则与边界：

1. 权限数组在服务端归一化：仅接受 `create` / `upload` / `modify` / `delete`，会转为小写、去重并固定顺序；非法值报 `40001 invalid share permission "..."`。
2. 仅目录分享可设置权限；对单文件分享设置写权限报 `40001 permissions can only be granted for folder shares`。空数组/省略表示只读。
3. 为分享新增写权限时，分享所有者所在用户组必须开启 `Escalate anonymity`；否则报 `40007 Group does not allow granting write permissions to anonymous share visitors`。
4. 组开关关闭后：已有分享的既有权限仍可保留、减少或全部撤销；给已有分享新增原先未授权的权限会被拒绝。开关变化不会追溯修改现有分享或文件（与界面文案一致）。
5. 分享所有者仍可随时编辑/删除自己的分享；原有 `share` / `share_download` 组权限、分享密码与过期时间等规则保持不变。匿名访问仍沿用原匿名用户组与 `ShareDownload` 限制。
6. 写权限同时授予该次操作的 `LockFile` 能力。DBFS 的 `getNavigator` 先加载 share 再判断能力；只有本次请求确实请求了写能力且分享权限放行时，才把标识 `shareWriteAuth` 置为 true，`bypassOwnerCheck` 才允许文件所有者校验放过。该标识在每次 `getNavigator` 开头重置，避免不同请求间残留。
7. 上传文件的所有者与容量归属仍为分享原所有者：上传校验使用目录/文件所有者计算配额与存储策略，不会把协作文件归属到匿名访客名下。
8. 分享权限保存在 JSON 中，旧分享默认 `permissions` 为空（只读），无需迁移。

**当前范围**：本批实现了分享链接的协同权限（包含“File permission management”中的分享链接权限设置部分）与用户组开关；独立于分享链接的文件/目录 ACL 与指定登录用户/用户组协作者已在第二批实现，见 [pro-remaining.md](pro-remaining.md)。用户组 `shareFree`、`allowDownloadShare` 的额外语义以及文件直链无视权限等仍保持原有 Pro 锁定状态。

## API

### 分享创建/更新

- 创建：`PUT /api/v4/share`
- 更新：`POST /api/v4/share/:id`
- 请求体（`ShareCreateService`）：`uri`、`is_private`、`password`、`downloads`、`expire`、`share_view`、`show_readme`、`note`、`permissions`。
- 示例：

```json
{
  "uri": "cloudreve://my/collab-test",
  "is_private": false,
  "downloads": -1,
  "expire": 0,
  "share_view": true,
  "show_readme": false,
  "permissions": ["create", "upload", "modify", "delete"]
}
```

- 响应（`service/explorer/response.go` 的 `Share`）：在原有 `id`、`url`、`owner`、`visited`、`expired` 等字段上新增 `permissions: ["..."]`（空数组省略）；公开信息接口同样返回该字段，不含任何密钥。
- 分享相关路由：`PUT /api/v4/share`、`POST /api/v4/share/:id`、`GET /api/v4/share/info/:id`、`GET /api/v4/share`、`DELETE /api/v4/share/:id`、`DELETE /api/v4/share`。

### 用户组开关

- 读取：`GET /api/v4/admin/group/:id`
- 更新：`PUT /api/v4/admin/group/:id`，请求体为 `{"group": {...完整组对象...}}`；在 `group.settings` 中增改 `esclate_anonymity`：

```json
{
  "group": {
    "id": 1,
    "name": "Admins",
    "permissions": "...",
    "max_storage": 1073741824,
    "settings": {
      "esclate_anonymity": true,
      "allowed_storage_policies": [1]
    }
  }
}
```

> 后端 `GroupSetting.EscalateAnonymity` 使用 `json:"esclate_anonymity,omitempty"`，因此关闭（false/未设置）时 GET 响应中不包含该字段；按“未包含=false”处理。新建用户组弹窗默认勾选开启，通过 `PUT /api/v4/admin/group/:id` 保存；通过 API 创建未带该字段的组保持关闭。生产实例的 Admin 组（id 1）在部署后已开启，User/Anonymous 保持未开启。

## 实现清单

后端补丁：[`patches/cloudreve-4.20.0-pro-share-backend.patch`](../patches/cloudreve-4.20.0-pro-share-backend.patch)（21,197 字节，13 个文件，+202/-28，叠加在 SSO 后端补丁之后）。

- `inventory/types/types.go`：`GroupSetting` 新增 `EscalateAnonymity`；`ShareProps` 新增 `Permissions []string`；新增四类权限常量与 `NormalizeSharePermissions`。
- `service/share/manage.go`：`ShareCreateService.Permissions`；将其传给 manager。
- `service/user/response.go`：用户组管理响应返回 `esclate_anonymity`。
- `pkg/filemanager/manager/manager.go`、`operation.go`：`CreateShareArgs.Permissions`；`CreateOrUpdateShare` 归一化/校验、仅目录、组开关门槛、写入 `shares.props.permissions`。
- `service/explorer/response.go`：分享响应输出 `permissions`。
- `pkg/filemanager/fs/dbfs/share_navigator.go`：保存 share 指针与 owner；`Root` 处理单文件分享；`Capabilities` 在只读基线能力上按 `permissions` 追加写能力并附带 `LockFile`。
- `pkg/filemanager/fs/dbfs/dbfs.go`：`getNavigator` 先加载 share 后做能力校验；新增 `shareWriteAuth`、`isShareWriteCapability`、`bypassOwnerCheck`、`WithBypassOwnerCheck`。
- `pkg/filemanager/fs/dbfs/{manage,upload,lock,policy,props}.go`：将 owner 校验改为受控的 `bypassOwnerCheck`；上传预校验错误改为 `ErrOwnerOnly`；`CancelUploadSession` 先取得上传能力导航。

前端补丁：[`patches/cloudreve-4.20.0-pro-share-frontend.patch`](../patches/cloudreve-4.20.0-pro-share-frontend.patch)（19,722 字节，13 个文件，+144/-16，叠加在 SSO 前端补丁之后）。

- `src/api/{explorer,dashboard,user}.ts`：`Share.permissions`、`ShareCreateService.permissions`、`GroupSetting.esclate_anonymity`。
- `src/component/FileManager/Dialogs/Share/ShareSetting.tsx`：`Share link collaboration` 折叠区、四个权限复选框、组关闭禁用逻辑与提示；导出 `sharePermissionOptions`。
- `src/component/FileManager/Dialogs/Share/ShareDialog.tsx`：表单初始值/回填 `permissions`，创建/编辑提交时带上权限数组。
- `src/redux/thunks/share.ts`：分享创建/更新请求透传 `permissions`。
- `src/component/Admin/Group/EditGroup/ShareSection.tsx`：解除 `Escalate anonymity` 的 Pro 锁并绑定组设置。
- `src/component/Admin/Group/NewGroupDIalog.tsx`：新建组默认 `esclate_anonymity: true`，移除无效的 `set_anonymous_permission` 权限位。
- `src/component/FileManager/ContextMenu/useActionDisplayOpt.ts`、`Explorer/EmptyFileList.tsx`、`NewButton.tsx`：分享文件系统按能力展示/隐藏 New、上传、重命名、删除等入口；只读或无权限分享不显示 New 与上传。
- `public/locales/{en-US,zh-CN}/application.json`：协同权限、组禁用提示、权限标签与错误文案。

## 构建与安装

在前后端仓库依次应用完整补丁链（本批新增最后一行）：

```bash
cd <cloudreve-src>
git apply <repo>/patches/cloudreve-4.20.0-baidu-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-sso-backend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-share-backend.patch

cd <cloudreve-frontend>
git apply <repo>/patches/cloudreve-4.20.0-baidu-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-events-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-sso-frontend.patch
git apply <repo>/patches/cloudreve-4.20.0-pro-share-frontend.patch
```

前端重新构建并打包内嵌 `assets.zip`（本批最终 788 个文件，17,615,850 字节；`assets/build/...` 为 ZIP 根）：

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

后端使用 Go 1.26.5 工具链构建，注入 `BackendVersion=4.20.0` 与 `LastCommit=pro-share`：

```bash
cd <cloudreve-src>
CGO_ENABLED=0 GOCACHE=<gocache> GOMODCACHE=<gomodcache> GOPROXY=off \
  <gomodcache>/golang.org/toolchain@v0.0.1-go1.26.5.linux-amd64/bin/go build \
  -trimpath -ldflags "-s -w -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro-share" \
  -o <cre-tools>/cloudreve-pro-share .
```

本批次二进制（历史值；当前二进制与校验值见 README 与 [pro-audit.md](pro-audit.md)）`<cre-tools>/cloudreve-pro-share`：`84,070,562` 字节，SHA-256

```text
b058370bb3ec31edd035f5e6789248ea5f79a9f791d2546dfb3ae8a31601027a
```

当时 `scripts/setup.sh` 的 `BIN_SHA256` 同步为此值；启动横幅显示 `V4.20.0 Commit #pro-share Pro=false`。

## 验证记录（2026-12-22）

测试实例：`<test-instance>`（端口 `127.0.0.1:5214`，测试库）；用于 SSO 联调的 `oidc_mock.py` 仍运行在 5298/5299 等 mock 端口；测试实例的生产目录与生产实例隔离。UI 自动化脚本位于 `<cre-tools>/`，截图位于 `shots-share/` 并已挑选复制到 `docs/ui/share/`。

| 项目 | 结果 |
| --- | --- |
| 后端构建 | `gofmt` 后 Go 1.26.5 构建成功；启动横幅 `V4.20.0 Commit #pro-share Pro=false`；启动无静态资源缺口警告 |
| 前端构建与类型检查 | `vite build` 成功，788 个资源打包为 17,615,850 字节 `assets.zip`；`tsc --noEmit` 仍为上游基线 233 条错误（本批修改文件无新增错误；`NewGroupDIalog.tsx` 的 `edges.storage_policies` 类型错误为上游既有） |
| API：文件夹分享权限 | 管理员创建 `collab-test` 分享并授予 `create/upload/modify/delete` 后，匿名访客可通过同一分享发现路径成功新建文件夹/文件、重命名/移动、上传（含分块会话与 chunk）、删除内容与删除文件；操作落在原所有者文件区 |
| API：无权限/非法输入 | 无权限分享创建目录返回 `403 Not supported action`；单文件分享设置权限返回 `40001 permissions can only be granted for folder shares`；非法权限值返回 `40001 invalid share permission "bogus"` |
| API：组开关 | Admin 组 `esclate_anonymity` 关闭时，新建带权限分享/为无权限分享新增权限返回 `40007`；保留既有权限、减少/撤销权限成功；重新开启后新增权限成功；恢复现场为 Admin=true、User/Anonymous 未设置 |
| 浏览器：匿名协同 | `u13_share_ui_flow.mjs` 9 PASS / 0 FAIL：授权目录的 New/上传/新建文件夹、重命名、删除、确认弹窗、无权限分享隐藏 New；截图 `shots-share/share-ui-*.png` |
| 浏览器：管理员分享弹窗 | `u13_share_admin_ui.mjs` 10 PASS / 0 FAIL：共享文件夹 dialog 勾选 Upload/Delete 保存后生成 `jAIR` 链接，匿名访客菜单出现 Upload files/Upload folder/Upload clipboard、文件右键菜单出现 Delete 而不出现 Create/Rename；截图 `share-ui-admin-*.png`、`share-ui-permission-specific.png` |
| 浏览器：组开关 + 编辑 | `u13_share_gate_ui.mjs` 10 PASS / 0 FAIL：组关闭时新分享弹窗显示橙色警告且四项禁用；编辑既有分享保留 Upload/Delete 勾选并可保存，取消 Delete 后立即禁用，保存后 API 权限变为 `['upload']`；截图 `share-gate-*.png` |
| 浏览器：组设置 UI | `u13_group_share_ui.mjs` 5 PASS / 0 FAIL：Admin 组 UI 可切换 `Escalate anonymity`，关闭保存→API false→刷新仍 false；再打开保存→API true→刷新 true；截图 `share-group-escalate-*.png` |
| 补丁链 | 从上游基线依次应用 5 组前后端补丁（baidu → multipolicy → events → sso → share）`git apply --check` 全部通过；新补丁可重复应用 |

## 生产部署与回退（分享批次，2026-12-22）

- 以下为分享批次部署历史；当前生产已继续升级到积分/VAS 与可用性审计构建（见 [pro-vas.md](pro-vas.md)、[pro-audit.md](pro-audit.md) 与 README）。
- 生产仓库：`<repo>`（`0.0.0.0:5212`）。部署前备份到 `<backup-dir>/`：旧二进制 `cloudreve-pro-sso-4.20.0`（84,066,466 字节，SHA-256 `11fa87…`）、停服后数据库备份 `cloudreve-pro-sso-before-share-20261222.db`、配置 `conf-before-share-20261222.ini`。
- 部署动作：停止旧后台任务，安装新二进制（84,070,562 字节，SHA-256 `b058370…`），后台任务启动；启动日志确认 `V4.20.0 Commit #pro-share Pro=false`、SQLite schema 已是最新、监听 5212、静态资源加载正常。
- 部署后核验：`/api/v4/site/ping` 返回 `4.20.0`；首页 200；管理员登录成功；SSO 六键仍默认关闭且公开登录配置无 `sso_providers`；活动日志开关仍为 `all`；生产库无测试分享、无百度凭证、用户仅 admin。随后通过 admin API 将生产 Admin 组 `esclate_anonymity` 设为 true（User/匿名组未开启）。
- 回退：停服后用备份二进制/数据库/配置恢复；测试实例的备份位于 `<test-instance>/bin` 与 `data`（含部署前各版 `cloudreve-pro-share-*`/`sharegate` 备份），生产二进制/数据库备份路径见上。
