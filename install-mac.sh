#!/bin/sh
# M4 相机工具 1.04 · macOS 深色主题版 · 一键安装
# 用法（把这一行粘贴到终端回车即可，不需要构建、不需要授权、不会再弹"Apple 无法验证"）：
#   curl -fsSL https://raw.githubusercontent.com/Sumu559/sony-a7m4-tool-mac/main/install-mac.sh | sh
#
# 原理：浏览器下载 zip 会给解压出的文件打上 com.apple.quarantine，
# 无 Apple Developer ID 公证的 ad-hoc 签名 App 因此被 Gatekeeper 拦截。
# 命令行下载 + 解压不会传播隔离属性，装好后双击即可直接使用。
set -eu

# api.github.com 比 github.com 稳定；若失效自动回退到网页下载地址。
API_URL='https://api.github.com/repos/Sumu559/sony-a7m4-tool-mac/releases/assets/970018466'
WEB_URL='https://github.com/Sumu559/sony-a7m4-tool-mac/releases/download/v1.04-mac-dark/M4-Camera-Tool-Mac-1.04-dark.zip'
SHA='11938f2459a9a63e59b34758ccf05152a77b4486e09bea1ec84897401b8d5a89'
SIZE=19863062
DEST="$HOME/M4相机工具"
WORK="$(mktemp -d)"
ZIP="$WORK/pkg.zip"

bytes() { wc -c < "$1" | tr -d ' '; }

echo '== 1/4 下载 M4 相机工具 1.04（约 19 MB） =='
: > "$ZIP"
URL="$API_URL"
i=0
while [ "$(bytes "$ZIP")" -lt "$SIZE" ] && [ "$i" -lt 30 ]; do
  SZ="$(bytes "$ZIP")"
  if [ "$SZ" -eq 0 ]; then
    curl -fsSL --http1.1 --connect-timeout 15 --max-time 300 \
      -H 'Accept: application/octet-stream' -o "$ZIP" "$URL" || true
  else
    curl -fsSL --http1.1 --connect-timeout 15 --max-time 300 \
      -H 'Accept: application/octet-stream' -H "Range: bytes=$SZ-" \
      -o "$WORK/part" "$URL" || true
    if [ -s "$WORK/part" ]; then cat "$WORK/part" >> "$ZIP"; fi
    rm -f "$WORK/part"
  fi
  i=$((i + 1))
  if [ "$i" -eq 10 ]; then URL="$WEB_URL"; fi
done
ACTUAL="$(bytes "$ZIP")"
if [ "$ACTUAL" != "$SIZE" ]; then
  echo "下载不完整（$ACTUAL / $SIZE 字节），网络不稳时请重新运行本命令。"
  rm -rf "$WORK"; exit 1
fi

echo '== 2/4 校验 SHA-256 =='
if ! printf '%s  %s\n' "$SHA" "$ZIP" | shasum -a 256 -c -; then
  echo '校验失败，请重新运行本命令。'
  rm -rf "$WORK"; exit 1
fi

echo '== 3/4 解压（命令行解压不会带上下载隔离属性） =='
if [ -e "$DEST" ]; then
  echo "目录已存在：$DEST"
  echo '如需重装，请先把它移到废纸篓再运行本命令。'
  rm -rf "$WORK"; exit 1
fi
mkdir -p "$DEST"
unzip -q "$ZIP" -d "$DEST"
xattr -cr "$DEST" 2>/dev/null || true
chmod +x "$DEST/dist/M4相机工具.command" "$DEST/首次运行-解除拦截.command" 2>/dev/null || true
rm -rf "$WORK"

echo '== 4/4 启动 =='
open "$DEST/dist/M4相机工具.app"
echo
echo "完成！工具已启动，安装位置：$DEST"
echo "以后直接双击 $DEST/dist/M4相机工具.app 即可，不会再出现拦截提示。"
