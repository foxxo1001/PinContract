"""确定性护栏异常类型。"""

from __future__ import annotations

from ..contract.errors import ContractError


class GuardrailInputMismatchError(ContractError):
    """显式传入的拓扑参数与从契约/网表派生的结果不一致（防伪造参数绕过护栏）。"""

    code = "GUARDRAIL_INPUT_MISMATCH"
