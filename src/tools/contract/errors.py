"""基线引擎异常类型（统一映射为 ``Exit 10`` 的确定性错误码）。"""

from __future__ import annotations

from ..errors import ToolError


class ContractError(ToolError):
    """基线引擎基础异常。"""

    code = "CONTRACT_ERROR"


class ContractPathError(ContractError):
    """契约内路径非法（绝对路径、跨盘符无法相对化等）。"""

    code = "INVALID_CONTRACT_PATH"


class ProtectedPathError(ContractError):
    """候选路径与受保护制品路径集合重叠（§1.1）。"""

    code = "PROTECTED_OUTPUT_PATH"


class ProtectedCachePathError(ProtectedPathError):
    """计划缓存/快照落点与受保护制品路径集合重叠（§5.4）。"""

    code = "PROTECTED_CACHE_PATH"


class ContractValidationError(ContractError):
    """``pin_contract.yaml`` 不符合 §3.1 Schema。"""

    code = "CONTRACT_SCHEMA_INVALID"

    def __init__(
        self, errors: list[str], message: str = "pin_contract.yaml 不符合 Schema。"
    ) -> None:
        super().__init__(message, schema_errors=list(errors))
        self.errors = list(errors)


class InvalidArgumentError(ContractError):
    """CLI 参数缺失或非法（``Exit 10``）。"""

    code = "INVALID_INPUT_OR_SCHEMA"


class InvalidEprj3EntryPathError(ContractError):
    """``--eprj3`` 未指向存在的 ``.eprj3`` 入口文件（§3.1.1）。"""

    code = "INVALID_EPRJ3_ENTRY_PATH"


class FirmwareHeaderNotFoundError(ContractError):
    """``--firmware-header`` 缺失或不是常规文件。"""

    code = "FIRMWARE_HEADER_NOT_FOUND"


class InvalidNetlistPathError(ContractError):
    """显式 ``--netlist`` 缺失或不是 ``.enet`` 文件。"""

    code = "INVALID_NETLIST_PATH"


class ContractNotFoundError(ContractError):
    """基线文件不存在（INTERFACES §1.3 示例 A）。"""

    code = "CONTRACT_NOT_FOUND"


class ContractAlreadyExistsError(ContractError):
    """目标基线已存在且未同时传 ``--force --confirm``（§2.5）。"""

    code = "CONTRACT_ALREADY_EXISTS"


class BaselineHasNoSignalsError(ContractError):
    """网表与固件头无法绑定出任何信号，无法生成合规基线。"""

    code = "BASELINE_HAS_NO_SIGNALS"


class SnapshotError(ContractError):
    """写前快照建立失败。"""

    code = "SNAPSHOT_FAILED"


class ContractSerializationError(ContractError):
    """基线序列化后回读不一致（确定性自检失败）。"""

    code = "CONTRACT_SERIALIZATION_UNSTABLE"


class ConstraintsNotFoundError(ContractError):
    """芯片约束 profile 或其 JSON Schema 不存在。"""

    code = "CONSTRAINTS_NOT_FOUND"


class SignalNotFoundError(ContractError):
    """``--signal`` 指向的信号不在基线中。"""

    code = "SIGNAL_NOT_FOUND"
