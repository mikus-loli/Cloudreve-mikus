#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [ ! -x bin/cloudreve ]; then
  echo "缺少 bin/cloudreve，请先运行 ./scripts/setup.sh" >&2
  exit 1
fi
if [ ! -f data/conf.ini ]; then
  echo "缺少 data/conf.ini，请先运行 ./scripts/setup.sh" >&2
  exit 1
fi
if [ ! -L bin/data ]; then
  echo "缺少 bin/data -> ../data 符号链接，请先运行 ./scripts/setup.sh" >&2
  exit 1
fi

exec ./bin/cloudreve server "$@"
