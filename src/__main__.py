"""``python -m pincontract`` 入口（安装后 ``src`` 映射为 ``pincontract`` 包）。"""

from __future__ import annotations

from .cli.main import entry

if __name__ == "__main__":
    entry()
