"""``remap`` 计划相关异常。"""

from __future__ import annotations

from ..contract.errors import ContractError


class PlanNotFoundError(ContractError):
    """找不到计划文件（或计划文件不可读）。"""

    code = "PLAN_NOT_FOUND"


class PlanCorruptError(ContractError):
    """计划文件不是合法 JSON 或结构不合契约。"""

    code = "PLAN_CORRUPT"


class PlanTamperedError(ContractError):
    """计划文件被篡改：重算的 plan_id / plan_sha256 与文件名或声明不一致。"""

    code = "PLAN_TAMPERED"


class StalePlanInputChangedError(ContractError):
    """预览后受保护制品已变化，计划输入哈希不再匹配。"""

    code = "STALE_PLAN_INPUT_CHANGED"
