"""tkinter 单窗口界面。

与 master 的差异：

- **布局用 grid** 替代 ``place(relx=...)`` 硬编码比例：窗口缩放、不同 DPI、
  不同系统字体下不再错位。
- **修样式失效**：master 里 ``Command2.TButton`` 被配置了两次，而「复制」按钮
  实际用的是 ``Command3.TButton``（从未配置），字体设置无效。现在统一一个样式。
- **修控件覆盖**：master 里 ``self.Check1`` 被赋值两次，第一个 Checkbutton
  失去引用（虽然 place 后仍显示，但无法再访问）。
- **剪贴板复用同一个 Tk 实例**：master 每次复制都 ``Tk()`` 新建一个隐藏窗口，
  连续复制会泄漏窗口句柄。
- **「小于 60k 不压缩」改为「小图轻压缩」**：勾选后小图仍按用户选的格式输出，
  只是换用保守质量参数，不再静默把格式改成「不压缩」。
- **失败不弹窗**：状态直接写在按钮文本上（master 用 ``messagebox`` 弹 traceback，
  格式不匹配这种可预期情况也会弹）。
- **耗时操作放后台线程**：master 在按钮回调里同步抓图+压缩，弱网下一次转换
  能把窗口冻住 30s 以上（系统判定「未响应」）。现在 worker 跑在 daemon 线程里，
  主线程只通过 ``after()`` 轮询结果队列，界面全程可响应。
- **新增代理设置二级对话框**：主窗口「代理」按钮 → 模态 Toplevel，
  三选一（直连 / 系统代理 / 手动 IP+端口），保存后立即生效并持久化到
  ``%LOCALAPPDATA%/imgtobase64/settings.json``，重开工具仍然有效。
"""

import queue
import threading
import traceback
from tkinter import StringVar, TclError, Tk, Toplevel, filedialog, messagebox, ttk

from src import image_mapping, my_tool, paths, settings

FONT = ("微软雅黑", 9)

MODE_LABELS = ("不压缩", "压缩至webp", "压缩至png")
MODE_HELP = "0=不压缩  1=webp（照片/动图）  2=png（色块/图标）"

SUCCESS_HINT = "点击复制"


class ProxyDialog(Toplevel):
    """代理设置二级对话框（模态）。

    三种模式单选：

    - 不使用代理（直连）—— 默认值，完全绕过系统代理
    - 使用系统代理 —— 交给 urllib 默认行为读注册表
    - 手动配置 IP + 端口 —— 只有选中时才启用下面两个输入框

    点「保存」才写盘并回调主窗口；「取消」/关窗口一律丢弃改动，
    所以用户乱点不会把配置改坏。
    """

    def __init__(self, master, on_saved=None):
        super().__init__(master)
        self.title("代理设置")
        self.resizable(False, False)
        self.transient(master)
        self.on_saved = on_saved

        current = settings.get_proxy()
        self._env_override = bool(current.get("from_env"))

        self.mode = StringVar(value=current["mode"])
        self.host = StringVar(value=current["host"])
        self.port = StringVar(value=str(current["port"]))

        self._build_widgets()
        self._sync_entry_state()

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.bind("<Escape>", lambda _event: self._on_cancel())
        self.bind("<Return>", lambda _event: self._on_save())

        self._center_on_parent(master)
        # 必须在窗口可见后再 grab，否则部分 Windows 主题下会 grab 失败
        self.after(50, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_set()
        except Exception:
            pass

    # ---------- 构建 ----------

    def _build_widgets(self):
        body = ttk.Frame(self, padding=16)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="代理方式", font=FONT).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        for index, mode in enumerate(settings.PROXY_MODES):
            ttk.Radiobutton(
                body,
                text=settings.PROXY_MODE_LABELS[mode],
                value=mode,
                variable=self.mode,
                command=self._sync_entry_state,
            ).grid(row=1 + index, column=0, columnspan=2, sticky="w", pady=2)

        ttk.Separator(body, orient="horizontal").grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=10
        )

        ttk.Label(body, text="地址", font=FONT).grid(
            row=5, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.host_entry = ttk.Entry(body, textvariable=self.host, font=FONT, width=22)
        self.host_entry.grid(row=5, column=1, sticky="ew", pady=4)

        ttk.Label(body, text="端口", font=FONT).grid(
            row=6, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.port_entry = ttk.Entry(body, textvariable=self.port, font=FONT, width=22)
        self.port_entry.grid(row=6, column=1, sticky="ew", pady=4)

        hint = "地址只填 IP 或主机名，例如 127.0.0.1；端口 1-65535"
        if self._env_override:
            hint = (
                f"⚠ 当前被环境变量 {settings.PROXY_ENV} 强制覆盖，"
                "保存后仍需清除该变量才会生效"
            )
        ttk.Label(body, text=hint, font=("微软雅黑", 8), foreground="#666").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

        self.error_text = StringVar(value="")
        ttk.Label(
            body,
            textvariable=self.error_text,
            font=("微软雅黑", 8),
            foreground="#c00",
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=9, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(
            buttons, text="取消", command=self._on_cancel, style="App.TButton", width=8
        ).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(
            buttons, text="保存", command=self._on_save, style="App.TButton", width=8
        ).grid(row=0, column=1)

    def _center_on_parent(self, master):
        self.update_idletasks()
        try:
            px, py = master.winfo_rootx(), master.winfo_rooty()
            pw, ph = master.winfo_width(), master.winfo_height()
            w, h = self.winfo_width(), self.winfo_height()
            self.geometry(f"+{px + (pw - w) // 2}+{py + (ph - h) // 3}")
        except Exception:
            pass  # 居中失败不影响功能

    # ---------- 交互 ----------

    def _sync_entry_state(self):
        """只有「手动配置」模式才启用两个输入框。"""
        state = "normal" if self.mode.get() == settings.PROXY_MODE_MANUAL else "disabled"
        self.host_entry.configure(state=state)
        self.port_entry.configure(state=state)
        self.error_text.set("")

    def _on_save(self):
        mode = self.mode.get()
        host = self.host.get().strip()
        port = self.port.get().strip()

        ok, message = settings.validate(mode, host, port)
        if not ok:
            self.error_text.set(message)
            return

        try:
            saved = settings.set_proxy(
                mode,
                host or settings.DEFAULT_HOST,
                port or settings.DEFAULT_PORT,
            )
        except OSError as exc:
            self.error_text.set(f"保存失败：{exc}")
            return

        if self.on_saved is not None:
            self.on_saved(saved)
        self.destroy()

    def _on_cancel(self):
        self.destroy()


class Application(ttk.Frame):
    """主窗口。所有控件用 grid 管理，两列等宽。"""

    def __init__(self, master=None):
        super().__init__(master, padding=12)
        self.grid(row=0, column=0, sticky="nsew")
        self.master.title("图片转Base64")
        self.master.resizable(True, False)

        self.result = ""
        self._clipboard = None  # 复用的隐藏 Tk，懒创建
        self._worker = None  # 当前后台线程，防重入
        self._queue = queue.Queue()  # worker → 主线程的结果通道

        self._configure_style()
        self._build_widgets()

    # ---------- 构建 ----------

    def _configure_style(self):
        style = ttk.Style(self)
        style.configure("App.TButton", font=FONT)
        style.configure("Copy.TButton", font=FONT)
        style.configure("App.TCheckbutton", font=FONT)
        style.configure("App.TCombobox", font=FONT)

    def _build_widgets(self):
        self.columnconfigure(1, weight=1)

        # 第 0 行：URL 输入 + 上传 + 转换
        ttk.Label(self, text="图片URL", font=FONT).grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.data_url = StringVar(value="")
        self.url_entry = ttk.Entry(self, textvariable=self.data_url, font=FONT)
        self.url_entry.grid(row=0, column=1, sticky="ew", pady=4)

        self.upload_button = ttk.Button(
            self, text="上传", command=self.do_upload, style="App.TButton", width=6
        )
        self.upload_button.grid(row=0, column=2, padx=(8, 4), pady=4)

        self.convert_button = ttk.Button(
            self, text="转换", command=self.do_trans, style="App.TButton", width=8
        )
        self.convert_button.grid(row=0, column=3, padx=(4, 0), pady=4)

        # 第 1 行：格式下拉 + 两个开关
        ttk.Label(self, text="输出格式", font=FONT).grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=4
        )
        self.mode_box = ttk.Combobox(
            self, state="readonly", values=MODE_LABELS, font=FONT, width=12
        )
        self.mode_box.current(0)
        self.mode_box.grid(row=1, column=1, sticky="w", pady=4)

        options = ttk.Frame(self)
        options.grid(row=1, column=2, columnspan=2, sticky="e", pady=4)

        self.small_opt = StringVar(value="1")
        ttk.Checkbutton(
            options,
            text="小图轻压缩(<60k)",
            variable=self.small_opt,
            style="App.TCheckbutton",
        ).grid(row=0, column=0, padx=(0, 12))

        self.with_md = StringVar(value="1")
        ttk.Checkbutton(
            options, text="md格式", variable=self.with_md, style="App.TCheckbutton"
        ).grid(row=0, column=1)

        # 第 2 行：复制按钮（兼状态显示）
        self.copy_text = StringVar(value=SUCCESS_HINT)
        self.copy_button = ttk.Button(
            self,
            textvariable=self.copy_text,
            command=self.do_copy,
            style="Copy.TButton",
        )
        self.copy_button.grid(
            row=2, column=0, columnspan=4, sticky="ew", pady=(12, 0), ipady=10
        )

        # 第 3 行：档位说明（左） + 代理状态与设置入口（右）
        bottom = ttk.Frame(self)
        bottom.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        bottom.columnconfigure(0, weight=1)

        ttk.Label(
            bottom, text=MODE_HELP, font=("微软雅黑", 8), foreground="#666"
        ).grid(row=0, column=0, sticky="w")

        self.proxy_text = StringVar(value="")
        ttk.Label(
            bottom, textvariable=self.proxy_text, font=("微软雅黑", 8),
            foreground="#666",
        ).grid(row=0, column=1, sticky="e", padx=(8, 6))

        self.proxy_button = ttk.Button(
            bottom, text="代理设置", command=self.do_proxy, style="App.TButton", width=9
        )
        self.proxy_button.grid(row=0, column=2, sticky="e")

        self._refresh_proxy_text()

    # ---------- 状态 ----------

    def _current_mode(self):
        return MODE_LABELS.index(self.mode_box.get())

    def _apply_result(self, result, status):
        """统一处理转换结果：成功写剪贴板并更新按钮文本，失败只更新文本。"""
        if result:
            self.result = result
            self._set_clipboard(result)
            self.copy_text.set(f"{SUCCESS_HINT}（{status}）")
        else:
            self.result = ""
            self.copy_text.set(f"失败：{status}")

    def _run_convert(self, worker):
        """后台线程跑转换，主线程轮询结果。

        tkinter 不是线程安全的：worker **只能**返回数据，绝不能碰控件。
        所有控件操作都留在主线程的 ``_poll_worker`` 里。
        """
        if self._worker is not None and self._worker.is_alive():
            return  # 已有任务在跑，忽略重复点击

        self.convert_button.configure(state="disabled")
        self.upload_button.configure(state="disabled")
        self.copy_text.set("making...")

        def target():
            try:
                self._queue.put(("ok", worker()))
            except Exception:
                # 真正的意外（编程错误）才带 traceback，由主线程弹窗
                self._queue.put(("crash", traceback.format_exc()))

        self._worker = threading.Thread(target=target, daemon=True)
        self._worker.start()
        self.after(80, self._poll_worker)

    def _poll_worker(self):
        """主线程侧：取结果或继续等；期间界面保持可响应。"""
        try:
            kind, payload = self._queue.get_nowait()
        except queue.Empty:
            self.after(80, self._poll_worker)
            return

        try:
            if kind == "ok":
                self._apply_result(*payload)
            else:
                self.result = ""
                self.copy_text.set("失败：内部错误")
                messagebox.showinfo(title="error", message=payload)
        finally:
            self._worker = None
            self.convert_button.configure(state="normal")
            self.upload_button.configure(state="normal")

    # ---------- 回调 ----------

    def do_upload(self):
        local_file_path = filedialog.askopenfilename(
            title="上传",
            filetypes=[
                ("image", image_mapping.SELECT_FILE_TYPES),
                ("All Files", "*"),
            ],
        )
        if not local_file_path:
            return

        mode = self._current_mode()
        small_opt = int(self.small_opt.get())
        with_md = int(self.with_md.get())
        self._run_convert(
            lambda: my_tool.convert_file(local_file_path, mode, small_opt, with_md)
        )

    def do_trans(self):
        url = self.data_url.get().strip()
        if not url:
            self.copy_text.set("请先填入图片URL")
            return

        mode = self._current_mode()
        small_opt = int(self.small_opt.get())
        with_md = int(self.with_md.get())
        self._run_convert(
            lambda: my_tool.convert_url(url, mode, small_opt, with_md)
        )

    def do_copy(self):
        if not self.result:
            return
        self._set_clipboard(self.result)
        self.copy_text.set(f"{SUCCESS_HINT}（已复制）")

    # ---------- 代理设置 ----------

    def _refresh_proxy_text(self):
        """把当前代理状态显示在底部；环境变量覆盖时加提示。"""
        try:
            self.proxy_text.set(settings.describe())
        except Exception:
            self.proxy_text.set("")

    def do_proxy(self):
        """打开代理设置二级对话框（模态）。保存后刷新底部状态。"""
        def on_saved(_config):
            self._refresh_proxy_text()

        ProxyDialog(self.winfo_toplevel(), on_saved=on_saved)

    # ---------- 剪贴板 ----------

    def _set_clipboard(self, text):
        """复用同一个隐藏 Tk 做剪贴板操作，避免每次复制都新建窗口。"""
        if self._clipboard is None:
            self._clipboard = Tk()
            self._clipboard.withdraw()
        self._clipboard.clipboard_clear()
        self._clipboard.clipboard_append(text)
        self._clipboard.update_idletasks()


def _preflight_tools() -> str:
    """启动前检查外部工具链，返回需要提示的文案（空串 = 一切正常）。

    打包分发最常见的坏法是「只拷了 exe，没拷 _internal/」。与其让用户
    点「转换」后看到一个 cwebp 的英文报错，不如启动就直说缺什么、在哪。
    """
    absent = paths.missing_tools()
    if not absent:
        return ""
    return (
        "外部工具缺失，压缩档位将不可用：\n\n"
        f"缺少：{', '.join(absent)}\n"
        f"期望目录：{paths.LIB_DIR}\n\n"
        "如果是拷贝安装的，请把整个 imgtobase64 文件夹一起复制，\n"
        "不要只复制 imgtobase64.exe（它依赖同级的 _internal/）。"
    )


def _safe_destroy(window):
    """销毁窗口，但容忍「它已经没了」。

    用户点 × 关窗时，Tk 会自己销毁根窗口，``mainloop()`` 随即返回；
    此时再调 ``destroy()`` 就是第二次销毁，抛

        TclError: can't invoke "destroy" command: application has been destroyed

    源码运行有控制台，这行异常只是难看；打包成 ``--windowed`` 的 exe 后
    没有控制台，PyInstaller 的兜底会把它弹成「Unhandled exception in script」
    对话框 —— 明明正常退出却像崩了。

    注意：**不要**在这里销毁 ``Application._clipboard`` 那个隐藏 Tk。
    实测显式销毁持有剪贴板的 Tk 会把剪贴板内容一并清掉，而进程正常退出
    反而不会（Windows 剪贴板归系统所有，进程退出时数据留下）。
    销毁它等于「关窗就丢复制结果」，与工具的核心用途相悖。
    """
    try:
        window.destroy()
    except TclError:
        pass


def run_gui():
    root = Tk()
    # 先立标题：预检弹窗出现时，背后的主窗口不该显示 "tk"。
    # Application 会再设一次（幂等），这里只是让首帧就正确。
    root.title("图片转Base64")

    # 拦下「点 × 关闭」，改成退出主循环，由下面的 finally 统一销毁 root。
    #
    # 不能交给 Tk 默认的 destroy 处理，原因有两个，都是实测出来的：
    #
    # 1. 默认处理会销毁 root，mainloop() 随即返回；finally 里再 destroy
    #    一次就是二次销毁 → TclError: can't invoke "destroy" command。
    # 2. 更严重：`_clipboard` 那个隐藏 Tk 还活着时，销毁 root 会让
    #    mainloop() **不返回**，进程挂住不退出（窗口消失了但 exe 还在）。
    #    用户只能去任务管理器杀进程。
    #
    # quit() 只让 mainloop 返回、不销毁任何窗口，两个问题一起消失。
    root.protocol("WM_DELETE_WINDOW", root.quit)

    try:
        warning = _preflight_tools()
        if warning:
            messagebox.showwarning("外部工具缺失", warning, parent=root)
        Application(root).mainloop()
    finally:
        _safe_destroy(root)


if __name__ == "__main__":
    run_gui()
