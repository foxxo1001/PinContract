"""PinContract 确定性工具层源码包。

仓库内以 ``src`` 为包根：``src.cli`` 是工具脚本入口层，``src.tools`` 是确定性引擎层；
经 ``pyproject.toml`` 安装后映射为 ``pincontract`` 包（``pincontract.cli`` / ``pincontract.tools``），
因此包内一律使用相对导入。分层依据 ``docs/ARCHITECTURE.md`` §3：
工具层不含任何模型调用、模型 SDK、API Key 或提示词，也不反向依赖任何宿主助手。
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
