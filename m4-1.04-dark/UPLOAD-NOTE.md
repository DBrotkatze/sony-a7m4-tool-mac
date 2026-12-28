# 关于本目录

本目录是 **M4 相机工具 1.04 macOS 自包含版（深色主题）** 的完整构建源码，与仓库根目录下的 1.03 移植版是两套独立实现，互不覆盖：

| | 根目录（1.03） | `m4-1.04-dark/`（本目录） |
|---|---|---|
| 形态 | venv + `install.command` 安装 | `M4相机工具.app` 自包含（内嵌 CPython 3.13 + tkinter + libusb） |
| 上游 | 1.03 | `no-fastboot-install/software` 1.04 |
| 授权 | 启动时 `sudo` | GUI 普通用户运行，USB 操作按需提权（`launchctl asuser` + FIFO 服务宿主） |
| 界面 | 原浅色 | 深蓝灰 + 琥珀金深色主题 |

## 构建

需要先准备上游 1.04 源码目录（`no-fastboot-install/software`，可从 [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) 获取），然后：

```bash
cd m4-1.04-dark
python3 build_mac.py --upstream /path/to/no-fastboot-install/software
```

产物在 `dist/`：`M4相机工具.app` 与 `M4相机工具.command`。构建脚本会通过 HTTP Range 从上游锁定 ZIP 只提取 2 个 `vendor/sony_pmca` 文件并校验 SHA-256，安装 macOS wheels，对上游 `app/` 应用 36 处精确补丁，内嵌可重定位 Python 运行时并附加 `com.apple.security.device.usb` entitlement，最后生成 496 文件的 SHA-256 完整性清单并自检。

## 为何没有 `.app` 二进制

`dist/` 约 54 MB 且含 ad-hoc 签名与 entitlement，不适合放进 git；请按上面步骤自行构建，或从 Releases 下载打包好的应用。

## 验证

`python3 tests/test_offline_mac.py`（15 项离线测试）、`--check`（完整性校验）、`mac-doctor`、`usb-probe` 均可用。真机已在 macOS 15.7.9 + ILCE-7M4 上完成认证、服务模式、版本与分区读取验证。
