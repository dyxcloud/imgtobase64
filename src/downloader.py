"""图片 URL 抓取与文件名推断。

与 master 的差异（都是风险修复，不是功能新增）：

1. **不再在 import 期调用 ``request.install_opener``**。原写法把「禁用系统代理」
   变成进程级副作用，任何 import 到本模块的代码都会被牵连，且无法复原。
   现在改为模块私有的 opener，只影响本模块的请求。
2. **代理可配置且持久化**：三种模式（直连 / 系统代理 / 手动 IP+端口），
   由 ``src.settings`` 读写 ``settings.json``。默认直连。
   opener 在**每次请求时按当前配置构造**，所以 GUI 里改完代理立刻生效，
   不需要重启，也不会因为模块级缓存而用旧值。
3. **补 ``User-Agent``**。urllib 默认 UA 会被大量图床/CDN 直接 403。
3. **补超时与响应大小上限**，避免坏 URL 把 GUI 卡死或吃满内存。
4. **修文件名推断**：原来正则 ``r"\\\\?.*"`` 实际是「可选反斜杠 + 任意内容」，
   会把整条路径截断；且原逻辑无条件给名字追加后缀，
   ``a.png`` 会变成 ``a.png.jpg``。现在先解析 URL path，再按
   「原有后缀 > Content-Type > URL 中出现过的后缀 > .jpg」的顺序定后缀。
5. **文件名清洗**，防止 URL 里的路径分隔符/非法字符逃出工作目录。
"""

import os
import re
from urllib import error, parse, request

from src import image_mapping, settings

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
TIMEOUT_SECONDS = 30
MAX_BYTES = 50 * 1024 * 1024

# 代理策略由 src.settings 统一管理（默认直连，可切系统代理或手动 IP+端口），
# 持久化在 %LOCALAPPDATA%/imgtobase64/settings.json。
# 环境变量 IMGTOBASE64_PROXY 存在时强制手动代理，便于脚本与排障。


def build_opener():
    """按**当前**代理配置构造 opener。

    不缓存成模块级常量：用户在二级对话框里改完代理后，
    下一次请求必须立刻走新配置。
    """
    spec = settings.proxy_spec()
    if spec is None:
        # 系统代理：交给默认 ProxyHandler 读注册表/环境变量
        return request.build_opener()
    return request.build_opener(request.ProxyHandler(spec))

_ILLEGAL_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class DownloadError(RuntimeError):
    """URL 抓取失败（网络、状态码、内容过大等）。"""


def _sanitize_name(name):
    """清洗文件名，只保留 basename 且去掉非法字符。"""
    name = os.path.basename(name or "")
    name = _ILLEGAL_NAME_CHARS.sub("_", name).strip(" .")
    return name or "image"


def _infer_filename(url, content_type):
    """由 URL 与 Content-Type 推断本地文件名（含后缀）。"""
    path = parse.urlparse(url).path
    name = _sanitize_name(parse.unquote(os.path.basename(path)))

    stem, ext = os.path.splitext(name)
    if ext.lower() in image_mapping.EXTENSIONS:
        return name

    mime = (content_type or "").split(";")[0].strip().lower()
    mapped = image_mapping.CONTENT_TYPES.get(mime)
    if mapped:
        return _sanitize_name(stem or "image") + mapped

    lowered = url.lower()
    for known in image_mapping.EXTENSIONS:
        if known in lowered:
            return _sanitize_name(stem or "image") + known

    return _sanitize_name(stem or "image") + ".jpg"


def fetch(url):
    """抓取 URL，返回 ``(bytes, 文件名)``。

    :raises DownloadError: 网络错误、非 200、内容为空或超限
    """
    url = (url or "").strip()
    if not url:
        raise DownloadError("URL 为空")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise DownloadError(f"只支持 http/https 链接：{url}")

    req = request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = build_opener()
    try:
        with opener.open(req, timeout=TIMEOUT_SECONDS) as response:
            if response.getcode() != 200:
                raise DownloadError(f"请求失败，HTTP {response.getcode()}：{url}")
            content_type = response.headers.get("Content-Type")
            data = response.read(MAX_BYTES + 1)
    except error.HTTPError as exc:
        raise DownloadError(f"请求失败，HTTP {exc.code}：{url}") from exc
    except error.URLError as exc:
        raise DownloadError(f"网络不可达（{exc.reason}）：{url}") from exc
    except TimeoutError as exc:
        raise DownloadError(f"请求超时（{TIMEOUT_SECONDS}s）：{url}") from exc

    if not data:
        raise DownloadError(f"响应内容为空：{url}")
    if len(data) > MAX_BYTES:
        raise DownloadError(
            f"图片超过 {MAX_BYTES // 1024 // 1024}MB 上限，已放弃：{url}"
        )
    return data, _infer_filename(url, content_type)


def fetch_to_file(url, directory):
    """抓取并落盘，返回 ``(文件路径, 文件名)``。"""
    data, filename = fetch(url)
    target = os.path.join(str(directory), filename)
    with open(target, "wb") as handle:
        handle.write(data)
    return target, filename


def main():
    """手工自检：抓一张图存到 workspace。"""
    import sys

    from src import paths

    if len(sys.argv) < 2:
        print("用法：python -m src.downloader <图片URL>")
        return
    paths.ensure_workspace()
    target, filename = fetch_to_file(sys.argv[1], paths.WORKSPACE)
    print(f"{filename} → {target} ({os.path.getsize(target)} bytes)")


if __name__ == "__main__":
    main()
