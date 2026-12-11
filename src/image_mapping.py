"""图片 MIME / 后缀 / data URI 头 / 魔数纯数据表。

本模块只放数据，不放逻辑；新增格式支持时**必须同时**更新：

- ``EXTENSIONS``        —— GUI 文件选择框与后缀白名单（唯一来源）
- ``CONTENT_TYPES``     —— HTTP Content-Type → 后缀
- ``BASE64_HEADERS``    —— 后缀 → data URI 头
- ``PNG_MAGIC``         —— png 魔数（用于判断能否直接喂给 pngquant）
"""

# GUI 文件选择框后缀（tkinter filetypes 用 ";" 分隔的字符串）
EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".ico", ".bmp", ".webp", ".tif", ".tiff", ".svg",
)

SELECT_FILE_TYPES = ";".join("*" + ext for ext in EXTENSIONS)

# HTTP Content-Type → 本地后缀
CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "application/x-jpg": ".jpg",
    "image/png": ".png",
    "application/x-png": ".png",
    "image/gif": ".gif",
    "image/x-icon": ".ico",
    "application/x-ico": ".ico",
    "image/bmp": ".bmp",
    "image/webp": ".webp",
    "image/tiff": ".tif",
    "application/x-tif": ".tif",
    "image/svg+xml": ".svg",
    "text/xml": ".svg",
}

# 后缀 → data URI 头
BASE64_HEADERS = {
    ".jpg": "data:image/jpeg;base64,",
    ".jpeg": "data:image/jpeg;base64,",
    ".png": "data:image/png;base64,",
    ".gif": "data:image/gif;base64,",
    ".ico": "data:image/x-icon;base64,",
    ".bmp": "data:image/bmp;base64,",
    ".webp": "data:image/webp;base64,",
    ".tif": "data:image/tiff;base64,",
    ".tiff": "data:image/tiff;base64,",
    ".svg": "data:image/svg+xml;base64,",
}

# 压缩目标格式 → 后缀（供 my_tool 使用）
OUTPUT_FORMATS = {
    1: ".webp",
    2: ".png",
}

PNG_MAGIC = "89504E47"

# 兼容旧名（master 存量代码使用下划线风格）
select_file_types = SELECT_FILE_TYPES
content_types = CONTENT_TYPES
base64headers = BASE64_HEADERS
file_header_png = PNG_MAGIC
