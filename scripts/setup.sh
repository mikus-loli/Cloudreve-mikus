#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="4.20.0"
BIN_SHA256="be398309ff9a1b13498102d323dc5de6b213daf9f300695f83a216ac5fef5e0b"

mkdir -p bin data
if [ ! -e bin/data ]; then
  ln -s ../data bin/data
elif [ ! -L bin/data ]; then
  echo "bin/data 已存在但不是指向 ../data 的符号链接，请手动处理后重试。" >&2
  exit 1
fi

if [ ! -x bin/cloudreve ]; then
  cat >&2 <<EOF
缺少自定义构建的 bin/cloudreve（Cloudreve ${VERSION} Pro 破解版 IsPro=true + 百度网盘存储策略（含可选直链模式）+ 自研 Pro 多存储策略、活动日志、SSO、分享协同、积分/VAS、可用性审计与第二批扩展：文件 ACL/协作者、真实支付网关与商店、付费分享与访客举报、SSO 绑定与 OIDC 自动建档、Pro 功能解锁、控制台首页更新日志）。
本项目包含对上游源码的修改，不再自动下载官方二进制。
请按 docs/baidu-netdisk.md、docs/pro-multipolicy.md、docs/pro-events.md、docs/pro-sso.md、docs/pro-share.md、docs/pro-vas.md、docs/pro-audit.md、docs/pro-lb-email.md 与 docs/pro-remaining.md 的构建步骤构建并安装，或从既有归档恢复。
期望 SHA-256：${BIN_SHA256}
EOF
  exit 1
fi

echo "${BIN_SHA256}  bin/cloudreve" | sha256sum -c -
echo "bin/cloudreve 已存在且为自定义构建，校验通过，跳过下载。"

if [ ! -f data/conf.ini ]; then
  secret="$(openssl rand -hex 32 2>/dev/null || od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
  umask 077
  cat > data/conf.ini <<EOF
[System]
Debug = false
Mode = master
Listen = 0.0.0.0:5215
SessionSecret = ${secret}
HashIDSalt = {HashIDSalt}
EOF
  echo "已生成 data/conf.ini（监听 0.0.0.0:5215）。"
else
  echo "data/conf.ini 已存在，保留现有配置。"
fi

cat <<'EOF'

准备完成。执行以下命令以前台方式启动：
  ./run.sh
然后访问 http://127.0.0.1:5215
EOF
