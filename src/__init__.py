"""imgtobase64 —— 图片转 base64 data URI 的包入口。

原先 ``bin/imgtobase64.py`` 只有一句 ``import gui_starter``，在 ``src/``
布局下必然 ``ModuleNotFoundError``。现在把「把仓库根加入 sys.path」
这一步收进包里，任何入口都能直接 ``from src import gui_starter``。
"""

__all__ = ["paths", "image_mapping", "downloader", "size_reduce", "my_tool", "gui_starter"]
__version__ = "2.0.0"
