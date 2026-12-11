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
"""

import queue
import threading
import traceback
from tkinter import Tk, StringVar, filedialog, messagebox, ttk

from src import image_mapping, my_tool

FONT = ("微软雅黑", 9)

MODE_LABELS = ("不压缩", "压缩至webp", "压缩至png")
MODE_HELP = "0=不压缩  1=webp（照片/动图）  2=png（色块/图标）"

SUCCESS_HINT = "点击复制"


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

        ttk.Label(self, text=MODE_HELP, font=("微软雅黑", 8), foreground="#666").grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(6, 0)
        )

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

    # ---------- 剪贴板 ----------

    def _set_clipboard(self, text):
        """复用同一个隐藏 Tk 做剪贴板操作，避免每次复制都新建窗口。"""
        if self._clipboard is None:
            self._clipboard = Tk()
            self._clipboard.withdraw()
        self._clipboard.clipboard_clear()
        self._clipboard.clipboard_append(text)
        self._clipboard.update_idletasks()


def run_gui():
    root = Tk()
    try:
        Application(root).mainloop()
    finally:
        root.destroy()


if __name__ == "__main__":
    run_gui()
