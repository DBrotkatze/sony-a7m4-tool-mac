# M4 相机工具 macOS 版（1.04）

基于 [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) 的 `no-fastboot-install/software` 1.04 源码移植的 macOS 原生版本。复用上游 **全部** 相机侧协议、认证、预编译 AArch64 RPC 工作器、p1 四点免签补丁、`dat4` 版本管理、256 KiB 流式备份与 Tkinter 桌面 UI；仅将主机侧 Windows 驱动/启动/进程锁层替换为 macOS 实现。

## 目录结构

```
m4-mac/
├── build_mac.py          # 一键构建脚本（远程 Range 提取锁定资产 + pip 依赖 + .app 打包）
├── mac/
│   ├── entry.py          # macOS 主入口（替换 app/entry.py）
│   ├── platform_info.py  # capability / 被动 IOKit 枚举 / MacHost（替换 app/agent_platform.py）
│   ├── admin.py          # 管理员授权、特权 FIFO 服务宿主
│   ├── helper.py         # 特权一次性 USB 内核驱动分离/重挂助手（仅 054C:0DA5/0336）
│   ├── usb_driver.py     # 替换 win_usb_driver.py（ServiceManager 的 driver_mod）
│   ├── mac_provider.py   # MacProvider（toolbox_engine 的 Provider 接口）
│   ├── integrity_lease.py# macOS flock 读租约（替换 app/integrity_lease.py）
│   ├── patch_recovery_registry.py
│   └── patches.py        # 36 处精确源码补丁（带源片段校验）
├── tests/test_offline_mac.py
├── 使用说明.md            # 用户手册（随 .app 分发）
└── dist/                  # 构建产物：M4相机工具.app、M4相机工具.command
```

## 构建

需要 macOS 12+、Python 3.12+（含 tkinter，用于构建期打包运行时）、网络访问（PyPI 与 GitHub 公开资产）：

```bash
python3 build_mac.py
```

构建脚本执行：
1. 校验上游 `assets-sources.json` 与 `assets-files.json` 的 ZIP 锁定摘要；
2. 通过 HTTP Range 仅下载 ZIP 中 2 个锁定的 `vendor/sony_pmca` 文件（`constants.py`, `crypto.py`），逐个核对 SHA-256，不下载 84.7 MiB 完整 Windows 包；
3. 安装 macOS 平台 wheel（`pyusb==1.3.1`、`libusb-package==1.0.30.0` 含 `libusb-1.0.dylib`、`importlib_resources==7.1.0` 等）；
4. 对上游 `app/` 应用 36 处精确补丁，剔除 Windows 专属 INF/PS1/C# 文件；
5. 复制可重定位 CPython 3.13（stdlib + tkinter + Tcl/Tk dylib）至 `.app/Contents/Resources/Python/`，并以 ad-hoc 签名附加 `com.apple.security.device.usb` 等 entitlements（外层 `.app` 签名不使用 `--deep`，避免剥离嵌套 entitlement）；
6. 生成 `app/release.json` 全量 SHA-256 清单、`Info.plist`、原生图标与启动器，并运行 `--check` 自检。

## 界面主题

GUI 采用深色「A7IV USB 维护工具」风格配色（由参考截图采样）：深蓝黑底 `#14171e`、蓝灰卡片/控件 `#1a202a`/`#212b39`/`#263141`、金黄强调 `#fbbf2b`、暗金主按钮 `#c18300`、浅色文字 `#e5e9f0`、次要文字 `#8997a9`、细边框 `#2a313e`。

配色通过 `mac/patches.py` 中对 `app/ui/simple_app.py` 的确定性补丁实现（常量定义 + clam ttk 样式 + 字面量全局替换），上游 GUI 布局与业务逻辑保持原样。注意 macOS Aqua 下 `tk.Button` 由系统原生绘制、会忽略 `-background`/`-foreground`，因此所有按钮已改为 `ttk.Button` 配 `M4.Primary/Secondary/Preset/Link.TButton` 自定义样式；`ttk.Scrollbar` 另需 `style.map` 覆盖 `disabled`/`active` 状态才能去掉 clam 默认白色滑块。

**改动配色后必须重新运行 `python3 build_mac.py`**，因为 `app/release.json` 是全量 SHA-256 清单，只改 `dist/` 里的源码会导致 `verify_release()` 失败。

## macOS 权限模型

Windows 版通过 UAC 安装 WinUSB INF 把 `054C:0336` 从 `USBSTOR` 切到 `WinUSB`。macOS 不允许加载第三方 kext（Apple Silicon + SSV），因此采用 libusb 1.0.30 的 Darwin device capture：

- `libusb_detach_kernel_driver()` → `IOServiceAuthorize()` + `USBDeviceReEnumerate(kUSBReEnumerateCaptureDeviceBit)`，终止 `AppleUSBMassStorage` 对接口 0 的占用；
- 该调用需要 **root** 或受限 entitlement `com.apple.vm.device-access`（ad-hoc 签名无法使用，会被 AMFI 终止）。因此通过 `osascript ... with administrator privileges` 请求一次管理员密码（与 Windows UAC 等价）；
- GUI 本身以普通用户运行；点击「进入服务模式」时，`backend_bridge.ServiceBridge` 通过一对 FIFO 启动 root 权限的 `service-host` 子进程，所有 USB 操作均在该特权会话内完成；
- **macOS 15.3+ 关键点**：直接由 Authorization Services 启动的 root 进程处于 system launchd 上下文，没有登录用户的 Aqua/TCC 责任进程，会被 `System Policy: deny(1) iokit-open-service IOUSBHostInterface` 拒绝，libusb 表现为 `IOCreatePlugInInterfaceForService: out of resources (0xe00002be)` / `LIBUSB_ERROR_OTHER (-99)`。本版本对特权命令统一使用 `launchctl asuser <控制台用户 UID>` 包装，并对内嵌 Python 附加 `com.apple.security.device.usb` entitlement，使 TCC 归属请求可在用户 GUI 会话中完成；
- `M4相机工具.app` 与 `M4相机工具.command` 均以普通用户运行 GUI/CLI，仅在进入服务模式或 USB 捕获/恢复时按需提权；
- macOS 15 Sequoia 起，对可移动卷的 USB 访问可能触发「可移动卷」隐私授权，需在「系统设置 → 隐私与安全性 → 可移动卷」中允许相应应用/终端；
- 退出服务模式后无需重启 Mac，相机切回 `054C:0DA5`，macOS 自动重新挂载存储卷。

## 离线验证与实机边界

```bash
python3 tests/test_offline_mac.py
```

离线测试覆盖补丁完整性、macOS 平台探测、被动 IOKit 解析、全量资产清单校验、`--check` / `--agent doctor` / `--agent status`、GUI 模块导入、macOS 文件锁与无 Windows 依赖扫描；使用模拟 USB 设备验证 `MacProvider` 与 `MacDriver` 的状态流转。

**真机验收进度（macOS 15.7.9 + ILCE-7M4）**：已验证被动 USB 枚举、`usb-probe` 完整 capture 时序（卸载存储卷 → `detach_kernel_driver` → `claim_interface` → 恢复驱动）、Senser 认证 `authenticate_with_fallback`（`first4`，3 轮通过），以及 **GUI 提权服务宿主的完整链路**：`recover_usb`（`USB_RESTORE_COMPLETE`）与 `enter_service`（认证 → 上传 18344 B 预编译 AArch64 工作器 → PID 910 就绪、报告版本 6.74、tmpfs 145 MiB、枚举 17 个分区 → 服务模式在线）。**尚未验收**：256 KiB 流式备份与 `p1` 写入/回滚。请勿在未验证前直接执行写入；上线前请先使用「备份」功能核对整盘 SHA-256。

## 参考与许可

- 上游源码与 USB 认证/工作器逻辑：GPL-3.0，见 `licenses/LICENSE`。
- 第三方运行组件沿用各自许可，见 `THIRD_PARTY.md`。
- 公开源码与运行包不含完整固件、相机固件库、机身绑定、p1 备份或私人日志。
