# 部署与运维

本文介绍如何使用预构建的 GHCR 镜像、Docker Compose、`docker run` 或本机进程来部署 Cloudreve-mikus（Cloudreve Pro 破解版），以及数据持久化、反向代理、配置覆盖、备份与升级。

## 镜像与运行环境

- 镜像：`ghcr.io/mikus-loli/cloudreve-mikus:latest`（以及 `main`、`v*`、`sha-<短提交>` 标签）。
- 架构：`linux/amd64`。
- 运行用户：UID/GID `1000`（容器内用户 `cloudreve`）。
- 数据目录：`/cloudreve/data`，镜像声明为 `VOLUME`。
- 默认端口：`5215`。
- 健康检查：`GET /api/v4/site/ping`（容器内置 `HEALTHCHECK`）。
- 镜像内的后端版本号报告为 `4.20.0-pro`，`IsPro=true`，`LastCommit=pro`。

镜像基于上游 Cloudreve 4.20.0 源码 + 仓库内补丁构建：Pro 破解（`IsPro=true`）并移植 Pan 等效功能，不含官方闭源程序。

## 使用 Docker Compose 部署（推荐）

要求 Docker 20.10+ 与 Compose v2。

```bash
git clone https://github.com/mikus-loli/Cloudreve-mikus.git
cd Cloudreve-mikus

# 拉取 GitHub Actions 发布的最新镜像并启动
docker compose pull
docker compose up -d
```

如果使用已经存在的镜像，`docker compose up -d` 不会重新构建；需要从源码本地构建时使用 `--build`：

```bash
docker compose up -d --build
```

打开 `http://<服务器地址>:5215`。首次启动会自动创建 `data/conf.ini`、SQLite 数据库和上传目录。

### Compose 可配置项

[`docker-compose.yml`](../docker-compose.yml) 支持以下环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CPRO_IMAGE` | `ghcr.io/mikus-loli/cloudreve-mikus:latest` | 使用的镜像，可固定为 `sha-*` 或版本标签 |
| `CPRO_CONTAINER_NAME` | `cloudreve-mikus` | 容器名 |
| `CPRO_PORT` | `5215` | 映射到宿主机的端口 |
| `CPRO_DATA_VOLUME` | `cpro_data` | 数据卷名称 |
| `NPM_REGISTRY` | `https://registry.npmjs.org/` | 仅本地构建时使用的 npm 源 |
| `TZ` | `Asia/Shanghai` | 容器时区 |

示例：修改端口与数据卷名：

```bash
CPRO_PORT=5216 CPRO_DATA_VOLUME=cpro_data_prod docker compose up -d
```

## 使用 docker run 部署

```bash
docker volume create cpro_data

docker run -d --name cloudreve-mikus --restart unless-stopped \
  -p 5215:5215 \
  -v cpro_data:/cloudreve/data \
  -e TZ=Asia/Shanghai \
  ghcr.io/mikus-loli/cloudreve-mikus:latest
```

### 关于绑定挂载

容器以 UID/GID 1000 运行。若要把数据目录挂载到宿主机目录，先确保目录对 UID 1000 可写，否则容器将无法创建数据库或上传文件：

```bash
mkdir -p ./cpro-data
sudo chown -R 1000:1000 ./cpro-data
docker run -d --name cloudreve-mikus --restart unless-stopped \
  -p 5215:5215 \
  -v "$PWD/cpro-data:/cloudreve/data" \
  ghcr.io/mikus-loli/cloudreve-mikus:latest
```

## 本机进程部署（非 Docker）

仓库根目录提供 `scripts/setup.sh` 与 `run.sh`，可在宿主机以独立进程运行自定义构建的二进制（与 Docker 实例互不干扰，适合多实例并存）：

```bash
# 1. 构建或放置 bin/cloudreve（见 development.md），然后初始化：
scripts/setup.sh
#    - 创建 bin/data -> ../data 符号链接
#    - 校验 bin/cloudreve 的 SHA-256
#    - 生成 data/conf.ini（监听 0.0.0.0:5215，随机 SessionSecret）

# 2. 前台启动：
./run.sh
```

数据目录为仓库内 `data/`（`conf.ini`、`cloudreve.db` 与上传文件），已被 `.gitignore` 排除。修改监听端口请编辑 `data/conf.ini` 的 `Listen`。

## 首次启动与管理员账号

1. 打开站点首页。
2. 注册一个账号。**空白数据库中没有任何默认用户**，第一个通过 `POST /api/v4/user` 注册的用户会自动被提升到 Admin 用户组。
3. 立刻用该账号登录，修改密码，并按需要限制或关闭公开注册（管理后台的用户/注册相关设置）。
4. 在管理后台把站点地址（`siteURL`）改成真实的对外访问地址；这会影响 SSO 回调、OAuth 授权和分享链接。

> 官方发行版与本仓库早期开发环境中的示例账号不会带入镜像或数据库，请勿在公网暴露默认测试密码。

## 数据卷与备份恢复

默认 Compose 卷为 `cpro_data`，挂载到 `/cloudreve/data`，包含：

- `conf.ini`（首次启动自动生成，含随机的 `SessionSecret`；其中 `HashIDSalt` 是旧版兼容占位，实际使用的 `hash_id_salt` 会在数据库初始化时生成并存入设置表）
- `cloudreve.db`（默认 SQLite 数据库）
- 上传的文件（当使用本地存储策略时）

### 备份

SQLite 建议先停止服务再备份，确保数据库一致：

```bash
docker compose stop

docker run --rm \
  -v cpro_data:/data:ro \
  -v "$PWD":/backup \
  alpine:3.23 \
  sh -c 'tar czf /backup/cpro-data-$(date +%F-%H%M%S).tar.gz -C /data .'

docker compose start
```

使用 `docker run` 命名卷时同理，将 `cpro_data` 换成实际卷名（`docker volume ls` 查看）。

### 恢复

```bash
docker compose down

# 先对当前数据卷做一次备份，再清空并解压
docker run --rm -v cpro_data:/data:ro -v "$PWD":/backup alpine:3.23 \
  sh -c 'tar czf /backup/cpro-data-before-restore.tar.gz -C /data .'

docker run --rm -v cpro_data:/data -v "$PWD":/backup alpine:3.23 \
  sh -c 'rm -rf /data/* && tar xzf /backup/cpro-data-YYYY-MM-DD-HHMMSS.tar.gz -C /data'

docker compose up -d
```

> 恢复会覆盖当前数据库与文件；恢复后请确认服务健康检查通过，并检查管理员登录与分享链接。若更换了 `SessionSecret` 或 `siteURL`，旧登录会话可能需要重新登录。

## 配置覆盖

容器内的默认配置文件位于 `/cloudreve/data/conf.ini`，首次启动时自动生成 `[System]` 段（`Listen = :5215` 等）。Cloudreve 支持通过环境变量覆盖配置与设置：

### 配置文件覆盖：`CR_CONF_*`

格式为 `CR_CONF_Section.Key=value`；有的部署平台会把点号替换成下划线，此时可用 `CR_CONF_Section__Key=value` 等价写法：

```yaml
environment:
  CR_CONF_System.Listen: ":5215"
  # 或
  CR_CONF_System__Listen: ":5215"
```

日志中会打印覆盖的键与值；不要把敏感信息直接放进这类环境变量。

### 站点设置覆盖：`CR_SETTING_*`

格式为 `CR_SETTING_<设置键>=<值>`，例如：

```bash
CR_SETTING_siteURL=https://pro.example.com
CR_SETTING_register_enabled=0
CR_SETTING_audit_log_enabled_events=all
```

这类覆盖优先级高于数据库中的设置，并且**每次启动都会覆盖数据库值**；同时日志会输出覆盖内容，因此只建议用于部署级固定项，不要把 SSO Secret、支付凭据等敏感信息写在这里。日常修改请在管理后台完成，或使用接口。

`siteURL` 可填写实际访问地址；有多个地址时按 Cloudreve 的规则以英文逗号分隔，首个作为主地址。SSO 的回调地址与 OAuth 授权会依赖它，请确保与实际浏览器访问地址一致。

## 反向代理与 HTTPS

服务监听 `5215`。如果前面有 Nginx/Caddy，建议只把服务端口暴露到本机，例如：

```yaml
ports:
  - "127.0.0.1:5215:5215"
```

然后由反向代理提供 HTTPS。应用需要在后台设置中把 `siteURL` 配置为最终对外地址。

Nginx 示例（按需调整）：

```nginx
server {
    listen 443 ssl http2;
    server_name pro.example.com;
    # ssl_certificate / ssl_certificate_key ...

    client_max_body_size 0;

    location / {
        proxy_pass http://127.0.0.1:5215;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_request_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
```

上传、下载、SSO 回调与分享预览都通过同一服务端口，确保代理不限制大请求体与长连接。

## 升级与回滚

### 升级

1. 阅读目标镜像对应的变更说明（升级前建议备份数据卷）。
2. 拉取新镜像并重建容器：

```bash
docker compose pull
docker compose up -d
```

3. 查看健康状态与日志：

```bash
docker compose ps
docker compose logs --tail=100 cloudreve-mikus
```

数据库会在启动时自动执行增量迁移（例如新增 `audit_logs` 表），旧库中的扩展设置键会在启动时补齐默认值。仍建议固定镜像标签并保留上一版镜像以方便回滚。

固定某个版本或提交：

```bash
CPRO_IMAGE=ghcr.io/mikus-loli/cloudreve-mikus:sha-<短提交> docker compose up -d
```

### 回滚

1. 将 `CPRO_IMAGE` 改回上一版镜像标签并 `docker compose up -d`。
2. 如果新版本已经修改了数据库且旧版本无法兼容，使用升级前的数据卷备份恢复（见上文）。
3. 回滚后再次检查 `siteURL`、SSO 回调与文件访问是否正常。

## 自动构建镜像（GitHub Actions）

工作流位于 [`.github/workflows/docker.yml`](../.github/workflows/docker.yml)，在以下情况触发：

- 推送到 `main` 分支；
- 推送形如 `v*` 的 Git 标签；
- 对 `main` 的 Pull Request（只构建验证，不推送镜像）；
- 手动 `workflow_dispatch`。

工作流使用 GitHub Actions 的 `GITHUB_TOKEN` 登录 GHCR，构建 `linux/amd64` 镜像并推送：

- `latest`（默认分支）
- `main`
- `v*` 标签
- `sha-<短提交>`

权限为 `contents: read`、`packages: write`。首次推送后，如果 GHCR 包不是公开的，需要在 GitHub 仓库的 Packages 页面把 `cloudreve-mikus` 包的可见性设置为 Public，或者在使用 `docker pull` 前执行：

```bash
echo "$GHCR_TOKEN" | docker login ghcr.io -u <github-username> --password-stdin
```

每次构建都会在 Docker 内从固定上游提交拉取源码并应用 [`patches/`](../patches/) 中的全部补丁，不复用本地的二进制或构建产物。

## 本地构建镜像

本地需要 Docker（BuildKit 可用）、可以访问 GitHub、npm 源与 Go 模块代理，以及几 GB 磁盘空间：

```bash
docker build -t cloudreve-mikus:local .

# Compose 本地构建
docker compose up -d --build
```

Dockerfile 使用以下构建参数，可按需覆盖：

| 参数 | 默认值 |
| --- | --- |
| `NODE_IMAGE` | `node:24-bookworm-slim` |
| `GO_IMAGE` | `golang:1.26.5-alpine` |
| `RUNTIME_IMAGE` | `alpine:3.23` |
| `APP_VERSION` | `4.20.0` |
| `LAST_COMMIT` | `pro` |
| `NPM_REGISTRY` | `https://registry.npmjs.org/` |
| `BACKEND_REPO` | `https://github.com/cloudreve/Cloudreve.git` |
| `BACKEND_REF` | `4ed77c12b03fc4bba6b42cc06b941e35166aa2ad` |
| `FRONTEND_REPO` | `https://github.com/cloudreve/frontend.git` |
| `FRONTEND_REF` | `092c1f54dfbead46213fc7d389283d8528779fc9` |

`IsPro=true` 在 Dockerfile 中硬编码（本仓库即破解版），不设构建参数。

示例：使用不同的镜像源或已有基础镜像：

```bash
docker build -t cloudreve-mikus:local \
  --build-arg NODE_IMAGE=node:24-bookworm-slim \
  --build-arg GO_IMAGE=golang:1.26.5-alpine \
  --build-arg NPM_REGISTRY=https://registry.npmmirror.com/ .
```

详细的本机（非 Docker）构建步骤与补丁顺序见 [构建与开发](development.md)。

## 媒体与离线能力

运行镜像只包含 `ca-certificates` 与 `tzdata`，**不包含** ffmpeg、LibreOffice、vips 或 Aria2。Cloudreve 对应的缩略图与离线下载开关默认是关闭的（`thumb_ffmpeg_enabled=0`、`thumb_vips_enabled=0`、`thumb_libreoffice_enabled=0` 等）。

如果需要视频缩略图、Office 文档预览或离线下载，可按需扩展镜像，例如在运行时阶段安装：

```dockerfile
RUN apk add --no-cache ffmpeg vips-tools libreoffice aria2
```

并在管理后台设置中启用对应能力。注意这些组件会明显增大镜像体积；升级后仍应重新验证。

## 日志、状态与资源

```bash
docker compose ps
docker inspect --format '{{.State.Health.Status}}' cloudreve-mikus
curl -fsS http://127.0.0.1:5215/api/v4/site/ping
docker compose logs -f --tail=200 cloudreve-mikus
```

健康检查会请求 `/api/v4/site/ping`，正常时返回版本信息（破解版为 `4.20.0-pro`）。生产环境建议限制该服务端口只对本机或内网开放，通过反向代理提供公网访问。

## 安全建议

- 首次注册完成后立即修改管理员密码，并关闭或限制公开注册。
- 不要把 `data/`、`conf.ini` 或包含凭据的备份提交到 Git。
- 通过 HTTPS 反代对外提供服务，并在后台将 `siteURL` 设置为 HTTPS 地址。
- 固定镜像标签或提交，升级前备份数据卷。
- 该项目是 Cloudreve Pro 的破解/移植版，官方未发布 Pro 的独立源码；详见 [README](../README.md) 的已知限制。
