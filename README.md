# M4 相机工具 · macOS 版

[![platform](https://img.shields.io/badge/platform-macOS%20Apple%20Silicon-brightgreen)](https://www.apple.com/macos/)
[![status](https://img.shields.io/badge/status-verified%20on%20hardware-brightgreen)](Mac使用说明.md)

索尼 A7M4（ILCE-7M4）相机工具的 **Apple Silicon Mac 原生移植版**。

> ## ✅ 一键安装（推荐，不会有拦截提示）
>
> 打开「终端」，粘贴下面这一行并回车，会自动下载、校验、解压并启动工具；**不需要构建，也不需要右键/授权**：
>
> ```bash
> curl -fsSL https://raw.githubusercontent.com/Sumu559/sony-a7m4-tool-mac/main/install-mac.sh | sh
> ```
>
> 命令行下载解压不会传播 macOS 的「下载隔离属性」，所以不会弹「Apple 无法验证」。装好后位于 `~/M4相机工具/dist/M4相机工具.app`，以后直接双击即可。

> ### ⚠️ 首次打开被拦？先看这里（macOS 正常行为，不是文件损坏）
>
> 双击 `.app` 出现「Apple 无法验证…恶意软件」时，任选一种，**只需做一次**：
> 1. **右键** `dist/M4相机工具.app` → **打开** → 点 **「仍要打开」**；
> 2. 终端执行 `xattr -cr <解压目录>`，再双击 `dist/M4相机工具.command`；
> 3. 双击包内 **`首次运行-解除拦截.command`** 自动清除隔离属性并启动。
>
> 原因：本工具为 ad-hoc 签名、没有付费 Apple Developer ID 公证，浏览器下载会给文件打上隔离属性。清掉后 `codesign -v` 仍为 `valid on disk`、`--check` 仍为 `integrity: true`。


> ## 📥 直接下载（无需 git / 无需编译）
>
> 到 [Releases 页面](https://github.com/Sumu559/sony-a7m4-tool-mac/releases/latest) 下载
> **[M4-Camera-Tool-Mac-1.03.zip](https://github.com/Sumu559/sony-a7m4-tool-mac/releases/download/v1.03-mac/M4-Camera-Tool-Mac-1.03.zip)**（约 5 MB）。
>
> 解压后：**① 双击 `install.command`**（首次自动装环境，约 1–3 分钟，需联网）→ **② 双击 `启动.command`** 打开工具。
> 启动时**会在终端里要求输入开机密码**（sudo，输入时屏幕不显示字符是正常的）：macOS 要求管理员权限才能接管被内核驱动占用的相机 USB 接口，否则 USB 操作会报 `Access denied (insufficient permissions)`。
> 如遇系统拦截：右键 → 打开；或在终端执行 `xattr -cr 解压后的目录`。
>
> 压缩包不含运行环境（Python 解释器软链到本机路径，打包给别人无法使用），由 `install.command` 在你自己的 Mac 上自动重建，因此任何 Apple Silicon Mac 都能用。

> ## 🆕 新版：1.04 深色主题自包含版（推荐新用户先用这个）
>
> 与上面的 1.03 移植版并列，仓库里新增了一套**完全独立**的 1.04 自包含版，全部内容在 [`m4-1.04-dark/`](m4-1.04-dark/)：
>
> - **🔐 校验下载完整性**：下载慢或中断会得到损坏的 zip。执行 `shasum -a 256 M4-Camera-Tool-Mac-1.04-dark.zip`，应为 `11938f2459a9a63e59b34758ccf05152a77b4486e09bea1ec84897401b8d5a89`；不一致请重新下载。解压后 `dist/` 应有 1521 个文件，`codesign -v dist/M4相机工具.app` 应返回 `valid on disk`。
> - **📦 直接下载**：[M4-Camera-Tool-Mac-1.04-dark.zip](https://github.com/Sumu559/sony-a7m4-tool-mac/releases/download/v1.04-mac-dark/M4-Camera-Tool-Mac-1.04-dark.zip)（约 19 MB，已内含完整源码，[Releases 页面](https://github.com/Sumu559/sony-a7m4-tool-mac/releases/tag/v1.04-mac-dark)也可下载）。解压后双击 `dist/M4相机工具.command`（或 `M4相机工具.app`）即可，**不用装 Python、不用编译、不用运行 install.command**。
> - **🎨 界面**：深蓝灰 + 琥珀金深色主题（深蓝黑底 `#14171e`、金黄强调 `#fbbf2b`、暗金主按钮 `#c18300`），详见 [`m4-1.04-dark/README.md`](m4-1.04-dark/README.md) 的「界面主题」。
> - **🔑 免 sudo 启动**：GUI 以普通用户运行，只在「进入服务模式」等 USB 操作时按需提权（`launchctl asuser` + FIFO 服务宿主），不再像 1.03 版那样启动时要求开机密码。
> - **🧩 内含运行环境**：`.app` 自包含 CPython 3.13 + tkinter + libusb，并带 `com.apple.security.device.usb` entitlement；内嵌 Python 与 496 文件 SHA-256 完整性清单由 `build_mac.py` 生成并签名。
> - **🛠 构建源码齐全**：36 处精确补丁、macOS 适配层、15 项离线测试都在 `m4-1.04-dark/`，可用 `python3 build_mac.py --upstream <上游1.04源码>` 复现构建。
>
> 真机已在 macOS 15.7.9 + ILCE-7M4 上完成 USB 认证、服务模式、版本与分区读取验证（256 KiB 流式备份与 `p1` 写入/回滚尚未验收，首次写入前请先备份并核对 SHA-256）。如遇系统拦截：右键 → 打开，或在终端执行 `xattr -cr 解压后的目录`。
>
> 两套版本互不覆盖：**根目录 = 1.03 移植版**，`m4-1.04-dark/` = **1.04 自包含版**。

> ⚠️ 这是给相机刷写自定义固件的工具，**存在变砖风险**。本移植版已完成离线验证与 **A7M4 实机全流程验证**。请在充分知悉风险的前提下使用，风险由使用者自行承担。详见 [Mac使用说明.md](Mac使用说明.md)。

## 这是什么

原版工具是 Windows x64 桌面程序，通过替换相机的 WinUSB 驱动与相机通信。本移植版做了如下适配：

- **协议核心原样保留**：USB 认证、身份识别、p1 完整备份、补丁写入、完整回读、菜单准备——这些经过审查的逻辑一行未改。
- **驱动层重写**：macOS 下 libusb 直接访问相机，移除了 Windows 的驱动替换、自签名证书、UAC 授权、计划任务、重启和 PowerShell 脚本。
- **平台适配**：文件锁、进程启动、字体图标、GUI 文案改为 macOS 版本；zig 交叉编译器改用 macOS 版（通过 pip 安装），squashfs 重建工具改用随包附带的 arm64 原生 `sqfs2tar` / `tar2sqfs`（squashfs-tools-ng 1.3.2）。
- **完整性清单重签**：`app/release.json` 按本包实际文件重新计算 SHA-256，保留原有的防篡改校验能力。

## 功能

- 只读连接诊断（相机枚举、型号与序列号哈希，不认证、不写固件）
- p1 完整备份读取
- 补丁写入 + 写后独立完整回读
- 标准 / 自定义相机菜单准备
- 恢复普通 USB 连接
- 图形界面 + 运行日志

## 环境要求

- **Apple Silicon Mac**（M1/M2/M3 等 arm64）—— 本包锁定 arm64 架构，Intel Mac 不支持
- **macOS** + Python 3.12/3.13（需含 tkinter）
- 相机以 **USB 海量存储模式**连接，使用**数据线**
- **管理员权限**：macOS 的 libusb 只有以 root 运行才能把相机 USB 接口从内核大容量存储驱动手中接管过来；`启动.command` 会在终端里用 `sudo` 请求密码（macOS 15.3+ 上通过系统密码框提权的进程无法正常捕获 USB 接口）。仅做只读诊断可用 `M4_NO_ELEVATE=1` 跳过提权
- 自行准备适用的 `BODYDATA.DAT`（本仓库不含任何固件或机身数据）

## 安装

克隆后**只需双击一次** `install.command`，它会自动创建 `.venv`、安装依赖、重建完整性清单并自检。

```bash
git clone https://github.com/Sumu559/sony-a7m4-tool-mac.git
cd sony-a7m4-tool-mac
open install.command   # 或双击
```

看到 `安装完成` 和 `"integrity": true` 即可。

手动安装（等效）：

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -B resign.py
.venv/bin/python -B -u run_mac.py --check
```

## 使用

- 双击 `启动.command` 打开图形界面
- 双击 `诊断连接.command` 做只读连接诊断（**建议先做这一步**）

界面上的「使用说明」按钮会打开 `Mac使用说明.md`，包含完整操作流程和测试三步走。

## 测试状态

| 项目 | 状态 |
|---|---|
| 完整性校验、GUI 启动、命令入口 | ✅ 离线通过 |
| 载荷交叉编译链（备份读取 / 标准菜单 / 自定义菜单） | ✅ 离线通过，产出有效 aarch64 ELF |
| 相机 USB 认证与服务模式切换 | ✅ 实机验证通过 |
| macOS libusb 接管内核驱动的实际行为 | ✅ 实机验证通过（终端 sudo 提权） |
| 备份 / 写入端到端流程 | ✅ 实机验证通过（p1 完整备份、补丁写入与回读、菜单准备） |

已在 A7M4 真机完成全流程验证：p1 分区完整备份（766 块 / 25,100,288 字节）与双向摘要校验、补丁写入与独立完整回读、initrd 重建、菜单准备与写入均通过。

## 目录结构

```
app/                  审查过的协议核心 + macOS 适配模块（mac_*.py）
vendor/sony_pmca/     认证所需的 Sony-PMCA-RE 常量与加密助手（原样保留）
vendor/python|usb|... 原包自带的第三方库副本（macOS 实际运行用 venv 的原生包）
requirements.txt      pip 依赖锁定（含 ziglang==0.15.2）
install.command       一键安装
启动.command          图形界面启动器（自动定位工具本体，可放桌面）
诊断连接.command      只读连接诊断
run_mac.py            macOS 入口（路径与 Tcl/Tk 环境设置）
resign.py             完整性清单重建脚本
Mac使用说明.md        Mac 版完整使用说明
```

> `.venv`（Python 环境）和 `state/`（运行记录）不入库，由安装脚本和运行过程生成。

## 致谢与来源

本项目是移植/改编作品，**不是完全原创**，特别感谢以下上游工作：

- 原版 A7M4 工具及免 Fastboot 方案：[Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware)，上游源码说明见 [README.upstream.md](README.upstream.md)
- 免 Fastboot 方案参考：[YuuLuo/a7c2-camera-tools](https://github.com/YuuLuo/a7c2-camera-tools)
- 连接状态与驱动分离参考：[QAQLeonard/a7c2-tools](https://github.com/QAQLeonard/a7c2-tools)
- 认证常量与加密助手：[ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)

第三方运行组件（PyUSB、libusb、Dissect、pyelftools、cryptography、Zig 等）沿用各自许可，详见 [THIRD_PARTY.md](THIRD_PARTY.md)。

## 免责声明

本工具仅供学习研究和个人合法设备使用。刷写自定义固件可能违反厂商保修条款、导致设备损坏或变砖。作者及贡献者不对任何直接或间接损失负责。使用者需自行确认操作的合法性与风险。

---

## 🧩 1.04 深色版完整源码（本仓库根目录）

之前只发布了打包产物 `dist/` 对应的 zip，源码散落在 `m4-1.04-dark/` 子目录里。现已把 **macOS 1.04 深色主题版的全部源码与脚本补传到仓库根目录**，clone 本仓库即可看到：

| 文件 | 作用 |
|---|---|
| `build_mac.py` | 一键构建脚本：校验锁定资产、装 macOS wheel、应用 36 处精确补丁、打包自包含 `.app` 并签名 |
| `mac/*.py` | macOS 适配层（IOKit 枚举、特权 FIFO、pyusb 驱动、36 处补丁、深色主题等，11 个文件） |
| `tests/test_offline_mac.py` | 15 项离线自检测试 |
| `BUILD.md` | 移植与构建说明（目录结构、构建步骤、真机验证状态） |
| `使用说明-1.04.md` | 1.04 深色版用户手册 |
| `build-report.json` | 构建报告：版本、补丁数、SHA-256 清单文件数、`--check` 结果 |

`m4-1.04-dark/` 子目录仍保留 1.04 的独立源码副本与 zip，Release 附件 `M4-Camera-Tool-Mac-1.04-dark.zip` 也已修复为干净签名版本，**直接下载使用请走 [Releases 页面](https://github.com/Sumu559/sony-a7m4-tool-mac/releases/latest)**。

### 自行构建

```bash
python3 build_mac.py --upstream <上游 1.04 的 no-fastboot-install/software 目录>
```

> 注意：本仓库根目录本身是上游 **1.03** 版源码树（含 `app/`、`vendor/`、`install.command` 等），不含 1.04 的 `assets-files.json` / `assets-sources.json` 锁定清单。要复现 1.04 构建，需把 `--upstream` 指向 1.04 版的上游 `no-fastboot-install/software`；仅想使用工具则无需构建，直接下载 Release 附件解压即用。

改过界面配色或补丁后必须重新运行 `python3 build_mac.py` 才会生效。

### 📚 单一附件，已内含完整源码

Release 只有一个附件 `M4-Camera-Tool-Mac-1.04-dark.zip`。**解压即可使用，无需自己构建**；包内同时附带完整源码供查看修改：

- `m4-mac/`：构建脚本、mac 适配层、离线测试、说明
- `upstream/no-fastboot-install/software/`：上游 1.04 源码
- `README-完整包.md`：目录说明

想自行构建时 `cd m4-mac && python3 build_mac.py`（需 Python 3.12+ 含 tkinter），默认上游路径已指向包内 `upstream/...`。
