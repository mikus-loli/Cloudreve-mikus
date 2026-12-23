# 构建与开发

本文说明仓库结构、Pro 破解方式、上游基线、补丁顺序、本地构建方式，以及如何验证构建结果。使用 Docker 部署请直接看 [部署与运维](deployment.md)。

## Pro 破解

官方演示站 <https://demo.cloudreve.org> 的 `/api/v4/site/ping` 报告版本号 `4.20.0-pro`，其前端 `version.json` 的打包名为 `cloudreve-frontend-pro`。官方没有发布单独的 Pro 源码仓库——Pro 与标准版使用同一套开源前后端源码，差异仅在：

- 后端构建标志 `IsPro=true`（`application/constants.IsPro`）；
- 前端 `assets.zip` 打包名 `cloudreve-frontend-pro`（`scripts/package-assets.py --name`）。

本仓库即按此复现：Dockerfile 与本地构建均硬编码 `IsPro=true`，打包名为 `cloudreve-frontend-pro`。前端动态门禁（首页「购买 Pro」按钮、Pro 徽标等）读取站点摘要的 `version.pro`，在 `IsPro=true` 时自动解锁。

前端另有 4 处**静态** Pro 门禁（数据驱动，不读取 `version.pro`）：负载均衡策略（`PolicyType.load_balance`）、「用户」类型自定义属性（`CustomPropsType.user`）、回执与超配额邮件模板。点击时仍弹 Pro 提示，与官方演示站行为一致，属于装饰性内容。

在破解之上，本仓库移植了 Pan 的全部功能补丁（见下节补丁顺序）。

## 技术架构

- **后端**：Go 1.26.5，基于 Cloudreve 4.20.0 `Cloudreve` 仓库。默认使用 SQLite，前端构建产物通过 `//go:embed assets.zip` 嵌入二进制。
- **前端**：React + Vite，基于 Cloudreve 官方 `frontend` 仓库的固定提交。
- **扩展实现**：源码级补丁，集中在 [`patches/`](../patches/)。
  - 百度网盘驱动：`pkg/filemanager/driver/baidu/`，存储策略向导与 OAuth 设备码授权。
  - 多存储策略：用户组 `allowed_storage_policies`、文件目录 `storage_policy_files` 覆盖与继承。
  - 活动日志：`ent/schema/audit_log.go`、`middleware/auditlog.go`、`audit_logs` 表与 `/api/v4/admin/event`。
  - SSO：`pkg/setting/sso.go`、`service/user/sso.go`、`/api/v4/session/sso/*`，支持 QQ Connect / Logto / OIDC。
  - 分享协同：动态分享导航器能力、`shares.props.permissions`、用户组 `escalate_anonymity`。
  - 积分/VAS：`inventory/vas.go`、`routers/controllers/vas.go`、`vas_*` 设置与前端管理页。
  - 审计修复：SSO 错误脱敏、Logto 直连参数、VAS OAuth scope/事务、金额与状态展示、空金额校验等。
  - 构建相关：确定性 ZIP 打包与 `-trimpath -buildvcs=false` 可复现构建。

## 上游基线

| 组件 | 仓库 | 提交 |
| --- | --- | --- |
| 后端 | <https://github.com/cloudreve/Cloudreve> | `4ed77c12b03fc4bba6b42cc06b941e35166aa2ad`（tag `4.20.0`） |
| 前端 | <https://github.com/cloudreve/frontend> | `092c1f54dfbead46213fc7d389283d8528779fc9` |

补丁以这两个提交为基线，**按顺序叠加**；每个补丁都只包含相对上一状态的增量。

## 补丁顺序

### 后端

1. [`cloudreve-4.20.0-baidu-backend.patch`](../patches/cloudreve-4.20.0-baidu-backend.patch)
2. [`cloudreve-4.20.0-pro-multipolicy-backend.patch`](../patches/cloudreve-4.20.0-pro-multipolicy-backend.patch)
3. [`cloudreve-4.20.0-pro-events-backend.patch`](../patches/cloudreve-4.20.0-pro-events-backend.patch)
4. [`cloudreve-4.20.0-pro-sso-backend.patch`](../patches/cloudreve-4.20.0-pro-sso-backend.patch)
5. [`cloudreve-4.20.0-pro-share-backend.patch`](../patches/cloudreve-4.20.0-pro-share-backend.patch)
6. [`cloudreve-4.20.0-pro-vas-backend.patch`](../patches/cloudreve-4.20.0-pro-vas-backend.patch)
7. [`cloudreve-4.20.0-pro-audit-backend.patch`](../patches/cloudreve-4.20.0-pro-audit-backend.patch)
8. [`cloudreve-4.20.0-pro-lb-email-backend.patch`](../patches/cloudreve-4.20.0-pro-lb-email-backend.patch)
9. [`cloudreve-4.20.0-pro-remaining-backend.patch`](../patches/cloudreve-4.20.0-pro-remaining-backend.patch)

### 前端

1. [`cloudreve-4.20.0-baidu-frontend.patch`](../patches/cloudreve-4.20.0-baidu-frontend.patch)
2. [`cloudreve-4.20.0-pro-multipolicy-frontend.patch`](../patches/cloudreve-4.20.0-pro-multipolicy-frontend.patch)
3. [`cloudreve-4.20.0-pro-events-frontend.patch`](../patches/cloudreve-4.20.0-pro-events-frontend.patch)
4. [`cloudreve-4.20.0-pro-sso-frontend.patch`](../patches/cloudreve-4.20.0-pro-sso-frontend.patch)
5. [`cloudreve-4.20.0-pro-share-frontend.patch`](../patches/cloudreve-4.20.0-pro-share-frontend.patch)
6. [`cloudreve-4.20.0-pro-vas-frontend.patch`](../patches/cloudreve-4.20.0-pro-vas-frontend.patch)
7. [`cloudreve-4.20.0-pro-audit-frontend.patch`](../patches/cloudreve-4.20.0-pro-audit-frontend.patch)
8. [`cloudreve-4.20.0-frontend-lockfile.patch`](../patches/cloudreve-4.20.0-frontend-lockfile.patch)
9. [`cloudreve-4.20.0-pro-lb-email-frontend.patch`](../patches/cloudreve-4.20.0-pro-lb-email-frontend.patch)
10. [`cloudreve-4.20.0-pro-remaining-frontend.patch`](../patches/cloudreve-4.20.0-pro-remaining-frontend.patch)

> 上游 `frontend` 在基线提交上的 `package-lock.json` 与 `package.json` 不同步。`cloudreve-4.20.0-frontend-lockfile.patch` 仅更新依赖锁文件，让 `npm ci --legacy-peer-deps` 可复现安装；它不改动任何运行时代码。pro-lb-email 与 pro-remaining 前端补丁在其后安装（它们是基线之上的增量）。

## 本地构建（非 Docker）

要求：

- Go 1.26.5（与 `go.mod` 的 toolchain 一致）
- Node.js 24 与 npm 11
- Git、Python 3、网络（GitHub、npm、Go 模块代理）

```bash
REPO="$PWD"  # 在仓库根目录执行
BUILD="/tmp/cloudreve-mikus-build"
mkdir -p "$BUILD"

# ---------- 前端 ----------
git clone https://github.com/cloudreve/frontend.git "$BUILD/frontend"
cd "$BUILD/frontend"
git checkout 092c1f54dfbead46213fc7d389283d8528779fc9

for p in \
  cloudreve-4.20.0-baidu-frontend.patch \
  cloudreve-4.20.0-pro-multipolicy-frontend.patch \
  cloudreve-4.20.0-pro-events-frontend.patch \
  cloudreve-4.20.0-pro-sso-frontend.patch \
  cloudreve-4.20.0-pro-share-frontend.patch \
  cloudreve-4.20.0-pro-vas-frontend.patch \
  cloudreve-4.20.0-pro-audit-frontend.patch \
  cloudreve-4.20.0-frontend-lockfile.patch \
  cloudreve-4.20.0-pro-lb-email-frontend.patch \
  cloudreve-4.20.0-pro-remaining-frontend.patch
do
  git apply --whitespace=nowarn "$REPO/patches/$p"
done

npm ci --legacy-peer-deps --no-audit --no-fund
NODE_OPTIONS=--max-old-space-size=6144 npm run build

python3 "$REPO/scripts/package-assets.py" \
  --build-dir build \
  --output "$BUILD/assets.zip" \
  --name cloudreve-frontend-pro \
  --version 4.20.0

# ---------- 后端 ----------
cd "$BUILD"
git clone https://github.com/cloudreve/Cloudreve.git backend
cd backend
git checkout 4ed77c12b03fc4bba6b42cc06b941e35166aa2ad

for p in \
  cloudreve-4.20.0-baidu-backend.patch \
  cloudreve-4.20.0-pro-multipolicy-backend.patch \
  cloudreve-4.20.0-pro-events-backend.patch \
  cloudreve-4.20.0-pro-sso-backend.patch \
  cloudreve-4.20.0-pro-share-backend.patch \
  cloudreve-4.20.0-pro-vas-backend.patch \
  cloudreve-4.20.0-pro-audit-backend.patch \
  cloudreve-4.20.0-pro-lb-email-backend.patch \
  cloudreve-4.20.0-pro-remaining-backend.patch
do
  git apply --whitespace=nowarn "$REPO/patches/$p"
done

cp "$BUILD/assets.zip" application/statics/assets.zip

CGO_ENABLED=0 go build -trimpath -buildvcs=false \
  -ldflags "-s -w \
    -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=4.20.0 \
    -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=pro \
    -X github.com/cloudreve/Cloudreve/v4/application/constants.IsPro=true" \
  -o "$BUILD/cloudreve" .

ls -lh "$BUILD/cloudreve" "$BUILD/assets.zip"
sha256sum "$BUILD/cloudreve" "$BUILD/assets.zip"
```

### 构建注意事项

- **不要用官方 `assets` git 子模块**：本项目的前端取自 `cloudreve/frontend` 的固定提交并通过补丁修改，`application/statics/assets.zip` 应由上面的流程生成。
- **版本文件**：上游前端的 `package.json` 版本号是 `4.0.0-next`，Vite 生成的 `build/version.json` 与后端版本不匹配时 Cloudreve 会忽略静态资源。`scripts/package-assets.py` 会把 `name` 写为 `cloudreve-frontend-pro`、`version` 写为 `4.20.0`，并把所有文件以 `assets/build/...` 为前缀打包。
- **确定性**：脚本固定 ZIP 时间戳 `(1980-01-01 00:00:00)` 与 Unix 文件权限并排序文件；Go 侧使用 `-trimpath -buildvcs=false`。在同一工具链与压缩库版本下重复构建得到相同 `assets.zip` 与二进制。
- **`go build` 环境**：需要 Go 1.26.5；如果系统只有旧版 Go，建议直接使用 Docker 构建。`CGO_ENABLED=0` 生成静态二进制。
- **静态资源覆盖**：若在 `data/statics/` 放置了前端文件，Cloudreve 会优先使用该目录而忽略内嵌 `assets.zip`；不要在数据目录残留旧的 `statics`。
- **Docker 内构建**：Dockerfile 使用相同的上游提交、补丁顺序与打包脚本，并硬编码 `IsPro=true`；要改补丁或更新上游时，同时更新 `Dockerfile` 的 ref 与本文档。

## 开发约定

- 每个批次的完整源码差异必须保留在 `patches/`，不要只提交二进制或构建产物。
- 新功能优先复用现有 JSON 字段或增量设置，避免破坏旧数据库；如确需新表（例如 `audit_logs`），必须在启动时自动创建并在批次文档中说明。
- 涉及凭据的字段不应出现在 URL、日志、管理员 API 明文响应或公开站点配置中；新增设置项时同步检查 `sanitize` 与审计字段脱敏。
- 修改前端后先运行 TypeScript 检查；仓库存在部分上游历史类型错误，可用日志确认自己改动的文件没有新增错误。
- 每次功能批次的实现、API/UI 测试与限制记录放在对应的 `docs/pro-*.md`，便于追溯。

## 版本信息与发行

- 二进制版本号仍为 `4.20.0`，`LastCommit` 固定为 `pro`（自定义构建），`IsPro=true`。
- 功能批次文档 `docs/pro-*.md` 中记录的 SHA-256 属于 Pan edition 构建；本仓库破解版构建（2026-12-23，Go 1.26.5 离线构建，含 pro-lb-email、pro-remaining 批次、百度直链模式与控制台首页更新日志替换）：二进制 `be398309ff9a1b13498102d323dc5de6b213daf9f300695f83a216ac5fef5e0b`（84,943,010 字节），内嵌 `assets.zip` `5a9b2517295b0110cc7ccd126041d390a1af3622a47f630f9b54d78d0bee2a38`（17,632,748 字节，787 个文件）。百度直链模式增量位于 `pro-lb-email` 之后生成的 `pro-remaining` 补丁，且 `pro-lb-email-frontend.patch` 含第二批之前的格式化归一化改动，需在 `frontend-lockfile` 之后应用。
- 本仓库不随附预编译二进制；公开的部署产物是 GHCR 镜像，见 [部署与运维](deployment.md)。

## 许可证

Cloudreve 及其前端采用 GNU General Public License v3.0。本仓库提供的补丁和构建脚本同样遵循 GPL-3.0；再分发或部署修改版时，请保留许可证、版权声明，并提供对应的完整修改源码（本仓库的 `patches/` 即为完整差异）。
