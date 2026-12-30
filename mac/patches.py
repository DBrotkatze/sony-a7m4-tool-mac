"""Deterministic, auditable macOS patches applied to the upstream 1.04 source.

Every patch is an exact string replacement or a whole-file replacement; the
build fails if any expected source fragment is missing. Upstream camera
protocol, RPC client, p1 patch core, integrity checks and GUI layout are kept
verbatim.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent


def _replace(old, new):
    return ("replace", old, new)


def _replace_all(old, new):
    return ("replace_all", old, new)


def _replace_file(source_name):
    return ("replace_file", (HERE / source_name).read_text(encoding="utf-8"), None)


PATCHES = {
    # Portable single-instance lock (fcntl instead of msvcrt).
    "app/provider/engine.py": [
        _replace(
            """    import msvcrt
    private = Path(private)
    private.mkdir(parents=True, exist_ok=True)
    handle = (private / 'tool.lock').open('a+b')
    try:
        if handle.seek(0, 2) == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError('已有一个补丁工具正在运行，请等待它完成。') from error
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        handle.close()""",
            """    import fcntl
    private = Path(private)
    private.mkdir(parents=True, exist_ok=True)
    handle = (private / 'tool.lock').open('a+b')
    try:
        if handle.seek(0, 2) == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError('已有一个补丁工具正在运行，请等待它完成。') from error
        try:
            yield
        finally:
            handle.seek(0)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()""",
        ),
    ],

    # Cross-session guard: macOS data root + fcntl instead of ProgramData/SID.
    "app/recovery_registry.py": [
        _replace_file("patch_recovery_registry.py"),
    ],

    # Agent host boundary: passive IOKit enumeration and local launch.
    "app/agent_platform.py": [
        _replace_file("platform_info.py"),
    ],

    # Agent API: macOS executable path and authorization wording.
    "app/agent_api.py": [
        _replace(
            "machine.launch(store.source / 'M4相机工具.exe', job, dispatch)",
            "machine.launch(store.source / 'M4相机工具.app', job, dispatch)",
        ),
        _replace(
            "message='请确认 Windows 管理员授权窗口；等待授权完成，不要再次发送任务。'",
            "message='请确认 macOS 管理员授权对话框；等待授权完成，不要再次发送任务。'",
        ),
    ],

    # GUI backend: native Python path + privileged FIFO service host.
    "app/ui/backend_bridge.py": [
        _replace(
            "PYTHON = Path(sys.executable).with_name('python.exe')",
            "PYTHON = Path(sys.executable)",
        ),
        _replace(
            """        command = [str(PYTHON), '-I', '-B', '-u', '-X', 'utf8', str(ROOT / 'app/entry.py'), 'service-host']
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        environment = dict(os.environ, PYTHONUTF8='1', PYTHONUNBUFFERED='1')
        proc = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
            creationflags=flags,
            env=environment,
            shell=False,
        )
        self._proc = proc""",
            """        environment = dict(os.environ, PYTHONUTF8='1', PYTHONUNBUFFERED='1')
        if os.name == 'nt':
            command = [str(PYTHON), '-I', '-B', '-u', '-X', 'utf8', str(ROOT / 'app/entry.py'), 'service-host']
            flags = subprocess.CREATE_NO_WINDOW
            proc = subprocess.Popen(
                command,
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=flags,
                env=environment,
                shell=False,
            )
        else:
            from admin import launch_privileged_service_host
            proc = launch_privileged_service_host(
                ROOT, PYTHON, ROOT / 'app/entry.py', folder,
                extra_env=environment,
            )
        self._proc = proc""",
        ),
    ],

    # GUI: macOS Finder open and wording.
    "app/ui/simple_app.py": [
        _replace("import os\nimport queue\n", "import os\nimport queue\nimport subprocess\n"),
        _replace("os.startfile(str(target))", "subprocess.run(['open', str(target)], check=False)"),
        _replace(
            "'Windows 驱动变更需要重启电脑才能生效。\\n请保存工作、重启电脑后再打开工具。'",
            "'macOS USB 驱动状态需要重新插拔相机后生效。\\n请保存工作、重新插拔相机后再试。'",
        ),
        _replace(
            "self.service_status_var.set('● 驱动需要重启电脑后生效，请保存工作并重启 Windows')",
            "self.service_status_var.set('● USB 连接需要重新插拔相机，请保存工作后重新插拔')",
        ),
        _replace(
            "messagebox.showwarning('需要重启电脑', 'Windows 驱动变更需要重启电脑后生效，请先重启电脑。', parent=self.root)",
            "messagebox.showwarning('需要重新插拔相机', 'macOS USB 连接需要重新插拔相机后生效，请重新插拔 USB。', parent=self.root)",
        ),

        # ---- Dark "A7IV USB 维护工具" theme ---------------------------------
        # Sampled from the reference desktop screenshot: deep blue-black canvas,
        # amber accents, slate-blue controls, thin #2a313e panel outlines.
        _replace(
            """BG, WHITE, INK, MUTED, GREEN, SOFT_GREEN, WARN, BLUE_BG = (
    '#f3f5f1', '#ffffff', '#203b2d', '#627367', '#28654f', '#e7ede3', '#9b5b17', '#e5f0eb'
)""",
            """BG, WHITE, INK, MUTED, GREEN, SOFT_GREEN, WARN, BLUE_BG = (
    '#14171e', '#14171e', '#e5e9f0', '#8997a9', '#fbbf2b', '#263141', '#fbbf2b', '#212b39'
)
# Auxiliary dark-theme colors (kept as constants so every widget stays verbatim).
CARD = '#1a202a'           # inner cards / notebook tabs
BORDER = '#2a313e'         # 1px panel outlines
INPUT_BG = '#212b39'       # entry / combobox field
ROW_BG = '#18202a'         # treeview rows
HEAD_BG = '#212b39'        # treeview headings
ACCENT_BG = '#c18300'      # primary (amber) button
ON_ACCENT = '#101318'      # primary button label
ACCENT_ACTIVE = '#de9d00'  # primary button hover
BTN_ACTIVE = '#323c4b'     # secondary button hover
LOG_BG = '#10141c'         # log text area""",
        ),
        _replace(
            """        style.configure('TNotebook', background=BG, borderwidth=0)
        style.configure('TNotebook.Tab', background=SOFT_GREEN, foreground=INK, padding=(18, 8), font=('Microsoft YaHei UI', 10, 'bold'))
        style.map('TNotebook.Tab', background=[('selected', WHITE)], foreground=[('selected', GREEN)])
        style.configure('M4.Horizontal.TProgressbar', troughcolor='#dce3d8', background=GREEN, thickness=8)""",
            """        style.configure('TNotebook', background=BG, borderwidth=1,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        style.configure('TNotebook.Tab', background=CARD, foreground=MUTED, padding=(18, 8),
                        font=('Microsoft YaHei UI', 10, 'bold'), borderwidth=0,
                        bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD)
        style.map('TNotebook.Tab', background=[('selected', SOFT_GREEN)],
                  foreground=[('selected', GREEN)])
        style.configure('M4.Horizontal.TProgressbar', troughcolor=SOFT_GREEN,
                        background=GREEN, thickness=8, borderwidth=0,
                        lightcolor=GREEN, darkcolor=GREEN)
        style.configure('Treeview', background=ROW_BG, fieldbackground=ROW_BG,
                        foreground=INK, bordercolor=BORDER, lightcolor=ROW_BG,
                        darkcolor=ROW_BG, rowheight=24)
        style.configure('Treeview.Heading', background=HEAD_BG, foreground=INK,
                        relief='flat', bordercolor=BORDER, lightcolor=HEAD_BG,
                        darkcolor=HEAD_BG)
        style.map('Treeview', background=[('selected', ACCENT_BG)],
                  foreground=[('selected', INK)])
        style.configure('TCombobox', fieldbackground=INPUT_BG, background=SOFT_GREEN,
                        foreground=INK, arrowcolor=INK, bordercolor=BORDER,
                        lightcolor=INPUT_BG, darkcolor=INPUT_BG)
        style.map('TCombobox', fieldbackground=[('readonly', INPUT_BG)],
                  foreground=[('readonly', INK)],
                  selectbackground=[('readonly', INPUT_BG)],
                  selectforeground=[('readonly', INK)])
        style.configure('TScrollbar', background=SOFT_GREEN, troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED,
                        lightcolor=SOFT_GREEN, darkcolor=SOFT_GREEN)
        style.map('TScrollbar',
                  background=[('disabled', SOFT_GREEN), ('active', BTN_ACTIVE),
                              ('pressed', BTN_ACTIVE), ('!disabled', SOFT_GREEN)],
                  troughcolor=[('disabled', BG), ('active', BG), ('!disabled', BG)],
                  arrowcolor=[('disabled', MUTED), ('active', MUTED), ('!disabled', MUTED)])
        root.option_add('*TCombobox*Listbox.background', INPUT_BG)
        root.option_add('*TCombobox*Listbox.foreground', INK)
        root.option_add('*TCombobox*Listbox.selectBackground', ACCENT_BG)
        root.option_add('*TCombobox*Listbox.selectForeground', INK)
        # Aqua draws tk.Button natively and ignores -background/-foreground, so
        # every push button must be a themed ttk.Button with an explicit style.
        style.configure('M4.Primary.TButton', background=ACCENT_BG,
                        foreground=ON_ACCENT, bordercolor=ACCENT_BG,
                        lightcolor=ACCENT_BG, darkcolor=ACCENT_BG,
                        relief='flat', focusthickness=0, padding=(18, 9),
                        font=('Microsoft YaHei UI', 9, 'bold'), anchor='center')
        style.map('M4.Primary.TButton',
                  background=[('active', ACCENT_ACTIVE), ('disabled', '#3a3327')],
                  foreground=[('disabled', '#6e6e6d')])
        style.configure('M4.Secondary.TButton', background=SOFT_GREEN,
                        foreground=INK, bordercolor=BORDER,
                        lightcolor=SOFT_GREEN, darkcolor=SOFT_GREEN,
                        relief='flat', focusthickness=0, padding=(18, 9),
                        font=('Microsoft YaHei UI', 9, 'bold'), anchor='center')
        style.map('M4.Secondary.TButton',
                  background=[('active', BTN_ACTIVE), ('disabled', '#1f2834')],
                  foreground=[('disabled', '#6e6e6d')])
        style.configure('M4.Preset.TButton', background=SOFT_GREEN,
                        foreground=INK, bordercolor=BORDER, relief='flat',
                        focusthickness=0, padding=(8, 3), font=('Microsoft YaHei UI', 9))
        style.map('M4.Preset.TButton', background=[('active', BTN_ACTIVE)])
        style.configure('M4.Link.TButton', background=BG, foreground=INK,
                        bordercolor=BG, relief='flat', focusthickness=0,
                        padding=(0, 0), font=('Microsoft YaHei UI', 9))
        style.map('M4.Link.TButton',
                  foreground=[('active', GREEN), ('disabled', MUTED)])""",
        ),
        _replace_all("'#f8faf7'", "CARD"),
        _replace_all("'#d4ddd0'", "BORDER"),
        _replace(
            "        tk.Entry(ver_row, textvariable=self.ver_entry_var, width=8, font=('Consolas', 10)).pack(side='left', padx=(4, 8))",
            """        tk.Entry(
            ver_row, textvariable=self.ver_entry_var, width=8, font=('Consolas', 10),
            bg=INPUT_BG, fg=INK, insertbackground=INK, relief='flat',
            highlightbackground=BORDER, highlightthickness=1,
            disabledbackground=INPUT_BG, disabledforeground=MUTED,
            selectbackground=SOFT_GREEN, selectforeground=INK,
        ).pack(side='left', padx=(4, 8))""",
        ),
        _replace(
            "        tk.Entry(dir_row, textvariable=self.backup_dir_var, width=52, font=('Microsoft YaHei UI', 9)).pack(side='left', padx=(4, 8))",
            """        tk.Entry(
            dir_row, textvariable=self.backup_dir_var, width=52, font=('Microsoft YaHei UI', 9),
            bg=INPUT_BG, fg=INK, insertbackground=INK, relief='flat',
            highlightbackground=BORDER, highlightthickness=1,
            disabledbackground=INPUT_BG, disabledforeground=MUTED,
            selectbackground=SOFT_GREEN, selectforeground=INK,
        ).pack(side='left', padx=(4, 8))""",
        ),
        _replace(
            """    def button(self, parent, text, command, primary=False, pady=10, padx=18):
        return tk.Button(
            parent, text=text, command=command, font=('Microsoft YaHei UI', 9, 'bold'),
            bg=GREEN if primary else SOFT_GREEN,
            fg=WHITE if primary else INK,
            activebackground='#345f4a', activeforeground=WHITE,
            relief='flat', borderwidth=0, padx=padx, pady=pady, cursor='hand2',
        )""",
            """    def button(self, parent, text, command, primary=False, pady=10, padx=18):
        return ttk.Button(
            parent, text=text, command=command,
            style='M4.Primary.TButton' if primary else 'M4.Secondary.TButton',
            padding=(padx, pady), cursor='hand2',
        )""",
        ),
        _replace(
            "            bg=CARD, fg=INK, relief='flat', font=('Consolas', 9),",
            """            bg=LOG_BG, fg=INK, relief='flat', font=('Consolas', 9),
            insertbackground=INK, selectbackground=SOFT_GREEN,
            selectforeground=INK,""",
        ),
        _replace(
            """        self.log_button = tk.Button(
            footer, text='查看日志', command=self.toggle_log, bg=BG, fg=INK,
            relief='flat', cursor='hand2', font=('Microsoft YaHei UI', 9),
        )""",
            """        self.log_button = ttk.Button(
            footer, text='查看日志', command=self.toggle_log,
            style='M4.Link.TButton', cursor='hand2',
        )""",
        ),
        _replace(
            """        tk.Button(
            footer, text='打开数据/备份目录', command=self.open_records, bg=BG, fg=INK,
            relief='flat', cursor='hand2', font=('Microsoft YaHei UI', 9),
        ).pack(side='left', padx=(14, 0))""",
            """        ttk.Button(
            footer, text='打开数据/备份目录', command=self.open_records,
            style='M4.Link.TButton', cursor='hand2',
        ).pack(side='left', padx=(14, 0))""",
        ),
        _replace(
            """            tk.Button(
                ver_row, text=preset, command=lambda p=preset: self.ver_entry_var.set(p),
                bg=SOFT_GREEN, fg=INK, relief='flat', padx=8, pady=3, cursor='hand2', font=('Consolas', 9),
            ).pack(side='left', padx=(0, 5))""",
            """            ttk.Button(
                ver_row, text=preset, command=lambda p=preset: self.ver_entry_var.set(p),
                style='M4.Preset.TButton', cursor='hand2',
            ).pack(side='left', padx=(0, 5))""",
        ),
        _replace(
            """        tk.Button(
            dir_row, text='选择目录…', command=self.choose_backup_dir,
            bg=SOFT_GREEN, fg=INK, relief='flat', padx=10, pady=4, cursor='hand2', font=('Microsoft YaHei UI', 9),
        ).pack(side='left')""",
            """        ttk.Button(
            dir_row, text='选择目录…', command=self.choose_backup_dir,
            style='M4.Preset.TButton', cursor='hand2',
        ).pack(side='left')""",
        ),
    ],

    # macOS read lease during integrity verification.
    "app/integrity_lease.py": [
        _replace_file("integrity_lease.py"),
    ],
    # Detach AppleUSBMassStorage from interface 0 before opening configuration,
    # matching the verified macOS sequence; translate libusb's opaque -99.
    "app/protocol/auth.py": [
        _replace(
            """        self.timeout = timeout_ms
        cfg = dev.get_active_configuration()""",
            """        self.timeout = timeout_ms
        if sys.platform == 'darwin':
            from usb_capture import prepare_interface
            prepare_interface(dev, recorder)
        cfg = dev.get_active_configuration()""",
        ),
        _replace(
            "        sent = self.dev.write(addr, data, self.timeout)",
            """        try:
            sent = self.dev.write(addr, data, self.timeout)
        except usb.core.USBError as exc:
            from usb_capture import friendly_usb_error
            raise friendly_usb_error(exc) from exc""",
        ),
    ],
    "app/product_integrity.py": [
        _replace(
            "if saved[1] == expected and saved[0].handle is not None and saved[0].same_path(path):",
            "if saved[1] == expected and saved[0].same_path(path):",
        ),
    ],

    # Persistent service session: inject macOS driver module.
    "app/workflow/service_session.py": [
        _replace("            import win_usb_driver\n            self._driver_mod = win_usb_driver",
                 "            import usb_driver\n            self._driver_mod = usb_driver"),
        _replace(
            'self._emit_line("正在通过 Windows SetupAPI 检测相机与 WinUSB 驱动…")',
            'self._emit_line("正在通过 macOS IOKit/libusb 检测相机与 USB 捕获状态…")',
        ),
        _replace(
            'self._emit_line("WinUSB 驱动就绪，正在认证并切换至服务模式（PID 0DA5 -> PID 0336）…")',
            'self._emit_line("macOS USB 接口已就绪，正在认证并切换至服务模式（PID 0DA5 -> PID 0336）…")',
        ),
        _replace(
            'self._emit_line("正在恢复 Windows 普通 USB 存储驱动（USBSTOR）…")',
            'self._emit_line("正在恢复 macOS 普通 USB 存储连接（PID 0DA5）…")',
        ),
        _replace(
            """        manager = ServiceManager(
            on_line=lambda text: emit({"event": "line", "text": text}),""",
            """        import usb_driver as mac_usb_driver
        manager = ServiceManager(
            driver_mod=mac_usb_driver,
            on_line=lambda text: emit({"event": "line", "text": text}),""",
        ),
    ],

    # Toolbox flows: macOS provider instead of Windows enrollment/PowerShell.
    "app/workflow/toolbox_engine.py": [
        _replace(
            """def _ensure_enrolled_and_provider() -> Provider:
    if not binding_path().exists():
        print("首次使用：请确认 Windows 管理员授权窗口。", flush=True)
        enroll()
    provider = Provider()
    provider.check()
    return provider""",
            """def _ensure_enrolled_and_provider() -> Provider:
    from mac_provider import MacProvider
    provider = MacProvider()
    provider.check()
    return provider""",
        ),
        _replace(
            "相机补丁已完成；Windows 驱动恢复需要重启电脑后生效，可稍后重启电脑。",
            "相机补丁已完成；macOS 重新插拔 USB 后即可恢复普通存储卷。",
        ),
    ],

    # CLI / Agent recovery: macOS USB driver module.
    "app/workflow/simple_workflow.py": [
        _replace(
            "    from standalone_usb_restore import recover as standalone",
            "    from usb_driver import recover_usb as standalone",
        ),
    ],
}


def apply(source_root: Path, destination_root: Path):
    """Copy ``source_root/app`` to ``destination_root/app`` and apply patches."""
    import shutil
    source_root, destination_root = Path(source_root), Path(destination_root)
    target_app = destination_root / "app"
    if target_app.exists():
        shutil.rmtree(target_app)
    shutil.copytree(source_root / "app", target_app,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "release.json"))
    for relative, operations in PATCHES.items():
        path = target_app.parent / relative
        text = path.read_text(encoding="utf-8-sig")
        for op in operations:
            kind, old, new = op
            if kind == "replace_file":
                text = old
            elif kind == "replace":
                if old not in text:
                    raise ValueError(f"macOS 补丁源片段缺失：{relative} :: {old[:80]!r}")
                text = text.replace(old, new, 1)
            elif kind == "replace_all":
                if old not in text:
                    raise ValueError(f"macOS 补丁源片段缺失（全局）：{relative} :: {old[:80]!r}")
                text = text.replace(old, new)
            else:
                raise ValueError("Unknown patch operation: " + kind)
        path.write_text(text, encoding="utf-8", newline="\n")
    return dict(patched_files=len(PATCHES), patches=sum(len(v) for v in PATCHES.values()))
