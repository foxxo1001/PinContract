"""路径解析基准与受保护制品路径集合（``docs/INTERFACES.md`` §1.1 / §3.1.1）。

- CLI 参数相对路径以 **CWD** 为基准；
- ``pin_contract.yaml`` 内的相对路径以 **``contract_dir = dirname(realpath(contract_path))``** 为基准；
- 受保护制品路径集合用于拦截 ``--output`` 与缓存/快照落点，全部按 ``realpath`` 归一化后
  逐路径分量比较（候选为目录时，包含任一受保护条目也视为重叠）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import ContractPathError, ProtectedCachePathError, ProtectedPathError

_ABSOLUTE_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/])")


def to_posix(path: Path | str) -> str:
    """把路径规范为 POSIX 正斜杠字符串（Windows 反斜杠统一为 ``/``）。"""
    return str(path).replace("\\", "/")


def is_absolute_path(value: str) -> bool:
    """判定字符串是否为绝对路径（POSIX ``/`` 或 Windows 盘符/UNC）。"""
    text = value.strip()
    if not text:
        return False
    return bool(_ABSOLUTE_RE.match(text))


def resolve_cwd(cwd: Path | str | None = None) -> Path:
    """解析 CLI 相对路径的基准目录（默认当前工作目录）。"""
    return Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()


def contract_dir_of(contract_path: Path) -> Path:
    """``contract_dir = dirname(realpath(contract_path))``。"""
    return Path(contract_path).resolve().parent


def resolve_contract_relative(contract_dir: Path, value: str) -> Path:
    """按 contract_dir 解析契约内相对路径；绝对路径一律拒绝（§3.1.1）。"""
    if is_absolute_path(value):
        raise ContractPathError(
            "pin_contract.yaml 中的路径必须为相对路径，禁止绝对路径或盘符。",
            value=value,
        )
    return (Path(contract_dir) / value.replace("\\", "/")).resolve()


def relative_to_contract(target: Path, contract_dir: Path) -> str:
    """把绝对路径转换为相对 contract_dir 的 POSIX 路径。"""
    target_path = _resolve(Path(target))
    base_path = _resolve(Path(contract_dir))
    try:
        relative = target_path.relative_to(base_path)
    except ValueError as exc:
        raise ContractPathError(
            "目标路径无法相对 contract_dir 表达（不在同一目录树或跨盘符）。",
            target=target_path.as_posix(),
            contract_dir=base_path.as_posix(),
        ) from exc
    return to_posix(relative) or "."


def paths_overlap(first: Path, second: Path) -> bool:
    """判定两条路径是否重合或存在目录包含关系。"""
    first_path = _resolve(Path(first))
    second_path = _resolve(Path(second))
    if first_path == second_path:
        return True
    return _is_within(first_path, second_path) or _is_within(second_path, first_path)


@dataclass(frozen=True)
class ProtectedPathSet:
    """受保护制品路径集合（§1.1）。"""

    entries: tuple[Path, ...] = ()

    @classmethod
    def build(
        cls,
        *,
        eprj3_path: Path | None = None,
        netlist_path: Path | None = None,
        firmware_header: Path | None = None,
        firmware_project_dir: Path | None = None,
        contract_path: Path | None = None,
        constraints_dir: Path | None = None,
        config_dir: Path | None = None,
    ) -> ProtectedPathSet:
        """按 §1.1 组装集合：``.eprj3`` 工程树、实际网表、固件头/工程、基线、约束库。"""
        entries: list[Path] = []
        if eprj3_path is not None:
            eprj3 = _resolve(Path(eprj3_path))
            entries.append(eprj3)
            entries.append(eprj3.parent)
        if netlist_path is not None:
            entries.append(_resolve(Path(netlist_path)))
        if firmware_header is not None:
            entries.append(_resolve(Path(firmware_header)))
        if firmware_project_dir is not None:
            entries.append(_resolve(Path(firmware_project_dir)))
        if contract_path is not None:
            entries.append(_resolve(Path(contract_path)))
        if constraints_dir is not None:
            entries.append(_resolve(Path(constraints_dir)))
        if config_dir is not None:
            entries.append(_resolve(Path(config_dir)))

        unique: list[Path] = []
        for entry in entries:
            if entry not in unique:
                unique.append(entry)
        return cls(entries=tuple(unique))

    def find_overlap(self, candidate: Path) -> Path | None:
        """返回首个与候选重叠的受保护路径；无重叠返回 ``None``。"""
        for entry in self.entries:
            if paths_overlap(candidate, entry):
                return entry
        return None

    def check(self, candidate: Path, *, cache: bool = False) -> None:
        """重叠即抛错：默认 ``PROTECTED_OUTPUT_PATH``，``cache=True`` 为 ``PROTECTED_CACHE_PATH``。"""
        overlap = self.find_overlap(candidate)
        if overlap is None:
            return
        error_cls = ProtectedCachePathError if cache else ProtectedPathError
        raise error_cls(
            "候选路径与受保护制品路径集合重叠，已拒绝执行且零写入。",
            candidate=_resolve(Path(candidate)).as_posix(),
            protected_entry=overlap.as_posix(),
        )


def _resolve(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError:  # pragma: no cover - 极端文件系统错误
        return path.absolute()


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True
