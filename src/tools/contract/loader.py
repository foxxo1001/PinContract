"""工作区加载：``pin_contract.yaml`` 及其引用制品的统一解析基准（INTERFACES §1.1 / §3.1 / §3.1.1）。

- CLI 命令行传入的相对路径以 **CWD** 为基准；
- ``pin_contract.yaml`` 内部记录的相对路径以 **``contract_dir = dirname(realpath(contract_path))``** 为基准，
  一律拒绝绝对路径；
- ``.eprj3`` 入口文件只接受 ``*.eprj3`` 常规文件（拒收裸目录），工程树根固定为其所在目录；
- ``.enet`` 未显式指定时按 §3.1.1 确定性发现（拒绝猜测，歧义即 ``Exit 10``）。

所有加载失败都以带稳定 ``code`` 的 :class:`ToolError` 抛出，统一映射 ``Exit 10``。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..netlist.errors import NetlistError
from ..netlist.parser import discover_netlist
from .digest import IntegrityTargets
from .errors import (
    ContractNotFoundError,
    ContractPathError,
    ContractValidationError,
    FirmwareHeaderNotFoundError,
    InvalidArgumentError,
    InvalidEprj3EntryPathError,
    InvalidNetlistPathError,
)
from .paths import (
    ProtectedPathSet,
    contract_dir_of,
    resolve_contract_relative,
    resolve_cwd,
    to_posix,
)
from .schema import ensure_valid_contract

DEFAULT_CONTRACT_NAME = "pin_contract.yaml"
DEFAULT_CONSTRAINTS_DIR = "configs/mcu"
EPRJ3_SUFFIX = ".eprj3"
ENET_SUFFIX = ".enet"


@dataclass(frozen=True)
class Workspace:
    """一次命令执行所需的全部已解析路径与基线文档（全部为绝对路径）。"""

    contract_path: Path
    document: dict[str, Any]
    eprj3_path: Path
    netlist_path: Path
    firmware_header: Path
    firmware_project_dir: Path | None
    constraints_dir: Path
    config_dir: Path | None
    profile: str
    protected: ProtectedPathSet

    # ------------------------------------------------------------ 常用访问器
    @property
    def contract_dir(self) -> Path:
        return contract_dir_of(self.contract_path)

    @property
    def eprj3_project_dir(self) -> Path:
        return self.eprj3_path.parent

    @property
    def baseline(self) -> dict[str, Any]:
        return self.document["baseline"]

    @property
    def mcu(self) -> dict[str, Any]:
        return self.baseline["mcu"]

    @property
    def mcu_designator(self) -> str:
        return str(self.mcu["designator"])

    @property
    def wifi_enabled(self) -> bool:
        return bool(self.mcu.get("wifi_enabled", False))

    @property
    def signals(self) -> list[dict[str, Any]]:
        return list(self.document["signals"])

    @property
    def locked_pins(self) -> list[str]:
        return list(self.document["locked_pins"])

    @property
    def power_nets(self) -> list[str]:
        return list(self.document.get("power_nets") or [])

    def signal(self, signal_id: str) -> dict[str, Any]:
        for signal in self.document["signals"]:
            if signal["id"] == signal_id:
                return signal
        raise InvalidArgumentError(f"基线中不存在信号 {signal_id!r}。", signal_id=signal_id)

    def resolve_contract_path(self, relative: str) -> Path:
        """按 contract_dir 解析基线内相对路径（如 ``signals[].fw.file``）。"""
        return resolve_contract_relative(self.contract_dir, relative)

    def fw_file(self, signal: Mapping[str, Any]) -> Path:
        return self.resolve_contract_path(str(signal["fw"]["file"]))

    def integrity_targets(self) -> IntegrityTargets:
        return IntegrityTargets(
            eprj3_project_dir=self.eprj3_project_dir,
            netlist_path=self.netlist_path,
            firmware_header=self.firmware_header,
            contract_path=self.contract_path,
        )

    def relative_to_contract(self, path: Path | str) -> str:
        """能相对 ``contract_dir`` 表达时返回 POSIX 相对路径，否则返回绝对 POSIX 路径。"""
        resolved = Path(path)
        try:
            return to_posix(resolved.relative_to(self.contract_dir))
        except ValueError:
            return resolved.as_posix()


@dataclass(frozen=True)
class WorkspaceOverrides:
    """CLI 覆盖项（相对 CWD，字符串原样保存，解析失败由加载器给出 ``Exit 10``）。"""

    eprj3: str | None = None
    netlist: str | None = None
    firmware_header: str | None = None
    profile: str | None = None


def load_workspace(
    *,
    contract: str | None = None,
    constraints_dir: str | None = None,
    cwd: Path | None = None,
    overrides: WorkspaceOverrides | None = None,
    require_netlist: bool = True,
) -> Workspace:
    """加载并校验基线，解析其引用的全部制品路径，组装受保护制品路径集合。"""
    base = resolve_cwd(cwd)
    overrides = overrides or WorkspaceOverrides()

    contract_path = (base / (contract or DEFAULT_CONTRACT_NAME)).resolve()
    if not contract_path.is_file():
        raw = contract if contract is not None else f"./{DEFAULT_CONTRACT_NAME}"
        raise ContractNotFoundError(
            f"未找到基线文件 {raw}，请检查 --contract 路径或先运行 pincontract init。",
            resolved_path=to_posix(contract_path),
        )
    document = _read_contract(contract_path)
    contract_dir = contract_dir_of(contract_path)

    eprj3_path = _resolve_eprj3(base, overrides.eprj3, document, contract_dir)
    netlist_path = _resolve_netlist(
        base, overrides.netlist, document, contract_dir, eprj3_path, require_netlist=require_netlist
    )
    firmware_header = _resolve_firmware_header(base, overrides.firmware_header, document, contract_dir)
    firmware_project_dir = _resolve_firmware_project_dir(document, contract_dir)

    constraints = (base / (constraints_dir or DEFAULT_CONSTRAINTS_DIR)).resolve()
    profile = overrides.profile or str(document["baseline"]["mcu"]["profile"])

    config_dir = _config_dir_for(constraints)
    protected = ProtectedPathSet.build(
        eprj3_path=eprj3_path,
        netlist_path=netlist_path,
        firmware_header=firmware_header,
        firmware_project_dir=firmware_project_dir,
        contract_path=contract_path,
        constraints_dir=constraints,
        config_dir=config_dir,
    )
    return Workspace(
        contract_path=contract_path,
        document=document,
        eprj3_path=eprj3_path,
        netlist_path=netlist_path,
        firmware_header=firmware_header,
        firmware_project_dir=firmware_project_dir,
        constraints_dir=constraints,
        config_dir=config_dir,
        profile=profile,
        protected=protected,
    )


def read_contract_document(path: Path | str) -> dict[str, Any]:
    """读取并做 Schema 校验的独立入口（供计划回放、测试与后续 ``sync``/``remap`` 复用）。"""
    return _read_contract(Path(path))


def config_dir_for(constraints_dir: Path) -> Path | None:
    return _config_dir_for(constraints_dir)


# ---------------------------------------------------------------------- 内部解析
def _read_contract(contract_path: Path) -> dict[str, Any]:
    try:
        text = contract_path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ContractValidationError(
            [f"无法以 UTF-8 读取基线文件：{exc}"], message="pin_contract.yaml 不可读。"
        ) from exc
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ContractValidationError(
            [f"YAML 解析失败：{exc}"], message="pin_contract.yaml 不是合法 YAML。"
        ) from exc
    ensure_valid_contract(document)
    return dict(document)


def _require_eprj3_entry(path: Path, *, argument: str, raw: str | None) -> Path:
    if not path.is_file() or path.suffix.lower() != EPRJ3_SUFFIX:
        raise InvalidEprj3EntryPathError(
            "必须指向存在的 .eprj3 入口文件（拒收目录或其他扩展名）。",
            argument=argument,
            value=raw,
            resolved=to_posix(path),
        )
    return path


def _resolve_eprj3(base: Path, override: str | None, document: Mapping, contract_dir: Path) -> Path:
    if override:
        return _require_eprj3_entry((base / override).resolve(), argument="--eprj3", raw=override)
    try:
        relative = str(document["baseline"]["eprj3_path"])
        candidate = resolve_contract_relative(contract_dir, relative)
    except ContractPathError as exc:
        raise exc.with_details(field="baseline.eprj3_path") from None
    return _require_eprj3_entry(candidate, argument="baseline.eprj3_path", raw=relative)


def _resolve_netlist(
    base: Path,
    override: str | None,
    document: Mapping,
    contract_dir: Path,
    eprj3_path: Path,
    *,
    require_netlist: bool,
) -> Path | None:
    if override:
        candidate = (base / override).resolve()
        if not candidate.is_file() or candidate.suffix.lower() != ENET_SUFFIX:
            raise InvalidNetlistPathError(
                "--netlist 必须指向存在的 .enet 网表文件。",
                argument="--netlist",
                value=override,
                resolved=to_posix(candidate),
            )
        return candidate
    configured = document["baseline"].get("netlist_path")
    if configured is not None:
        try:
            candidate = resolve_contract_relative(contract_dir, str(configured))
        except ContractPathError as exc:
            raise exc.with_details(field="baseline.netlist_path") from None
        if not candidate.is_file():
            raise InvalidNetlistPathError(
                "baseline.netlist_path 指向的网表文件不存在。",
                argument="baseline.netlist_path",
                value=str(configured),
                resolved=to_posix(candidate),
            )
        return candidate
    try:
        return discover_netlist(eprj3_path)
    except NetlistError as exc:
        if not require_netlist and exc.code == "NETLIST_NOT_FOUND":
            return None
        raise


def _resolve_firmware_header(base: Path, override: str | None, document: Mapping, contract_dir: Path) -> Path:
    if override:
        candidate = (base / override).resolve()
        source = "--firmware-header"
    else:
        try:
            candidate = resolve_contract_relative(
                contract_dir, str(document["baseline"]["firmware_pin_header"])
            )
        except ContractPathError as exc:
            raise exc.with_details(field="baseline.firmware_pin_header") from None
        source = "baseline.firmware_pin_header"
    if not candidate.is_file():
        raise FirmwareHeaderNotFoundError(
            "固件引脚头文件不存在或不是常规文件。",
            argument=source,
            resolved=to_posix(candidate),
        )
    return candidate


def _resolve_firmware_project_dir(document: Mapping, contract_dir: Path) -> Path | None:
    configured = document["baseline"].get("firmware_project_dir")
    if configured is None:
        return None
    try:
        candidate = resolve_contract_relative(contract_dir, str(configured))
    except ContractPathError as exc:
        raise exc.with_details(field="baseline.firmware_project_dir") from None
    if not candidate.is_dir():
        raise InvalidArgumentError(
            "baseline.firmware_project_dir 指向的目录不存在。",
            value=str(configured),
            resolved=to_posix(candidate),
        )
    return candidate


def _config_dir_for(constraints: Path) -> Path | None:
    """``--constraints-dir`` 默认 ``configs/mcu``；其上一级若含 ``schemas/`` 即 ``configs/`` 根。"""
    if (constraints.parent / "schemas").is_dir() or constraints.name.lower() == "mcu":
        return constraints.parent
    return None
