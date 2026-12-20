#!/bin/sh
# 首次启动时生成部署专用的内部同步密钥；后续重启只复用，不改写。
set -eu

target="${1:?请指定同步密钥文件路径}"
owner="${2:-}"
dir="$(dirname "$target")"
mkdir -p "$dir"
chmod 700 "$dir"

if [ ! -s "$target" ]; then
    tmp="${target}.tmp.$$"
    umask 077
    head -c 32 /dev/urandom | base64 | tr -d '\r\n' > "$tmp"
    mv "$tmp" "$target"
fi

if [ -n "$owner" ]; then
    chown "$owner" "$dir" "$target"
fi
chmod 600 "$target"
