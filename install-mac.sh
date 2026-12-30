#!/bin/sh
# M4 相机工具 1.04 · macOS 深色主题版 · 一键安装（多线程加速版）
# 用法（把这一行粘贴到终端回车即可，不需要构建、不需要授权、不会再弹"Apple 无法验证"）：
#   curl -fsSL https://raw.githubusercontent.com/Sumu559/sony-a7m4-tool-mac/main/install-mac.sh | sh
#
# 原理：浏览器下载 zip 会给解压出的文件打上 com.apple.quarantine，
# 无 Apple Developer ID 公证的 ad-hoc 签名 App 因此被 Gatekeeper 拦截。
# 命令行下载 + 解压不会传播隔离属性，装好后双击即可直接使用。
# 下载采用 8 路并发分段 + 断点缓存，比单连接快约 10 倍，中断后重跑不会重下已完成的分段。
set -eu

# 主源 raw.githubusercontent.com（CDN 缓存、最快），失败自动回退。
RAW_URL='https://raw.githubusercontent.com/Sumu559/sony-a7m4-tool-mac/main/m4-1.04-dark/M4-Camera-Tool-Mac-1.04-dark.zip'
API_URL='https://api.github.com/repos/Sumu559/sony-a7m4-tool-mac/releases/assets/970018466'
WEB_URL='https://github.com/Sumu559/sony-a7m4-tool-mac/releases/download/v1.04-mac-dark/M4-Camera-Tool-Mac-1.04-dark.zip'
SHA='11938f2459a9a63e59b34758ccf05152a77b4486e09bea1ec84897401b8d5a89'
SIZE=19863062
DEST="${M4_DEST:-$HOME/M4相机工具}"
CACHE="${M4_CACHE:-$HOME/.m4-tool-download}"
WORK="$(mktemp -d)"
ZIP="$WORK/pkg.zip"

CHUNKS=16
WORKERS=8
CHUNK_SIZE=$(( (SIZE + CHUNKS - 1) / CHUNKS ))
mkdir -p "$CACHE"

fsize() { wc -c < "$1" | tr -d ' '; }

fetch_chunk() {
  i="$1"
  start=$((i * CHUNK_SIZE))
  end=$((start + CHUNK_SIZE - 1))
  [ "$end" -ge "$SIZE" ] && end=$((SIZE - 1))
  want=$((end - start + 1))
  out="$CACHE/part.$i"
  if [ -f "$out" ] && [ "$(fsize "$out")" -eq "$want" ]; then return 0; fi
  for url in "$RAW_URL" "$API_URL" "$WEB_URL"; do
    n=0
    while [ "$n" -lt 2 ]; do
      n=$((n + 1))
      if curl -fsSL --http1.1 --connect-timeout 10 --max-time 90 \
           -H 'Accept: application/octet-stream' -H "Range: bytes=$start-$end" \
           -o "$out.tmp" "$url" && [ "$(fsize "$out.tmp")" -eq "$want" ]; then
        mv "$out.tmp" "$out"
        return 0
      fi
      rm -f "$out.tmp"
    done
  done
  return 1
}

worker() {
  w="$1"
  i="$w"
  while [ "$i" -lt "$CHUNKS" ]; do
    fetch_chunk "$i" || exit 1
    printf '  分段 %d/%d 完成\n' "$((i + 1))" "$CHUNKS"
    i=$((i + WORKERS))
  done
}

echo '== 1/4 下载 M4 相机工具 1.04（约 19 MB，8 路并发加速） =='
w=0
while [ "$w" -lt "$WORKERS" ]; do
  worker "$w" &
  w=$((w + 1))
done
if ! wait; then
  echo
  echo '部分分段下载失败。已下载的分段已缓存，直接重新运行本命令即可续传。'
  rm -rf "$WORK"; exit 1
fi

i=0
: > "$ZIP"
while [ "$i" -lt "$CHUNKS" ]; do
  cat "$CACHE/part.$i" >> "$ZIP"
  i=$((i + 1))
done
ACTUAL="$(fsize "$ZIP")"
if [ "$ACTUAL" != "$SIZE" ]; then
  echo "下载不完整（$ACTUAL / $SIZE 字节），请重新运行本命令续传。"
  rm -rf "$WORK"; exit 1
fi

echo '== 2/4 校验 SHA-256 =='
if ! printf '%s  %s\n' "$SHA" "$ZIP" | shasum -a 256 -c -; then
  echo '校验失败，请重新运行本命令。'
  rm -rf "$CACHE" "$WORK"; exit 1
fi

echo '== 3/4 解压（命令行解压不会带上下载隔离属性） =='
if [ -e "$DEST" ]; then
  echo "目录已存在：$DEST"
  echo '如需重装，请先把它移到废纸篓再运行本命令。'
  rm -rf "$CACHE" "$WORK"; exit 1
fi
mkdir -p "$DEST"
unzip -q "$ZIP" -d "$DEST"
xattr -cr "$DEST" 2>/dev/null || true
chmod +x "$DEST/dist/M4相机工具.command" "$DEST/首次运行-解除拦截.command" 2>/dev/null || true
rm -rf "$CACHE" "$WORK"

echo '== 4/4 启动 =='
open "$DEST/dist/M4相机工具.app"
echo
echo "完成！工具已启动，安装位置：$DEST"
echo "以后直接双击 $DEST/dist/M4相机工具.app 即可，不会再出现拦截提示。"
