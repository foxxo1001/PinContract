"""确定性工具层的统一错误基类。

每个子系统异常都携带 ``(exit_code, code, message, details)`` 四元组，CLI 入口把它原样映射进
``docs/INTERFACES.md`` §1.3 的 ``error`` 对象并按 ``exit_code`` 退出；调用方不得再靠字符串匹配判定。
"""

from __future__ import annotations

from typing import Any

from .exit_codes import INVALID_INPUT_OR_SCHEMA


class ToolError(Exception):
    """带退出码与稳定错误码的工具层异常基类。"""

    exit_code: int = INVALID_INPUT_OR_SCHEMA
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = dict(details)

    def to_error(self) -> dict[str, Any]:
        """返回统一包络中的 ``error`` 对象。"""
        return {"code": self.code, "message": self.message, "details": self.details}

    def with_details(self, **extra: Any) -> ToolError:
        """返回追加了诊断信息的同一异常（供上层补充上下文后重新抛出）。"""
        self.details.update(extra)
        return self


class IntegrityMismatchError(ToolError):
    """只读命令执行期间受保护制品哈希发生变化（结果不可信，按内部错误处理）。"""

    exit_code = 1
    code = "INTEGRITY_MISMATCH"


class EdaBridgeUnavailableError(ToolError):
    """lceda-pro 桥接不可用（缺失、版本不符、会话失败或尚未生产化）。"""

    exit_code = 11
    code = "EDA_BRIDGE_UNAVAILABLE"
