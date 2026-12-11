"""兼容入口：保留 ``bin/imgtobase64.py`` 这个历史调用方式。

真正的实现搬到了 ``src/imgtobase64.py``，这里只做转发，
这样 ``python bin/imgtobase64.py`` 与 ``python -m src.imgtobase64``
行为完全一致，老脚本/快捷方式不会失效。
"""

import sys
from pathlib import Path

# 仓库根加入 sys.path，使 `from src import ...` 在直接执行本文件时可用
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.imgtobase64 import main  # noqa: E402  (必须在 sys.path 修补之后)

if __name__ == "__main__":
    raise SystemExit(main())
