"""网表格式识别、解析入口与 ``.enet`` 确定性发现。

发现规则严格对齐 ``docs/INTERFACES.md`` §3.1.1：

1. 扫描 ``eprj3_project_dir`` 及其 ``exports/`` 子目录中的 ``*.enet``（排除隐藏文件
   与备份文件）；
2. **Step 1**：优先匹配原理图网表命名 ``*-Schematic.enet`` / ``schematic.enet``，
   恰好 1 个则选中，≥2 个返回 ``AMBIGUOUS_NETLIST_CANDIDATES``；
3. **Step 2**：Step 1 为 0 个时统计全部候选：恰好 1 个选中；0 个返回
   ``NETLIST_NOT_FOUND``；≥2 个返回 ``AMBIGUOUS_NETLIST_CANDIDATES`` 并列出全部候选。
"""

from __future__ import annotations

from pathlib import Path

from .errors import (
    AmbiguousNetlistCandidatesError,
    NetlistNotFoundError,
    NetlistParseError,
    UnsupportedNetlistFormatError,
)
from .jlc_eda import parse_jlc_eda
from .model import Netlist, NetlistFormat
from .protel2 import parse_protel2

NETLIST_SUFFIX = ".enet"
EXPORTS_DIR_NAME = "exports"
_BACKUP_SUFFIXES = (".bak", ".tmp", "~")
_BOMS = (b"\xef\xbb\xbf",)


def read_text(path: Path) -> str:
    """读取网表文本：去 UTF-8 BOM，UTF-8 严格解码，失败时回退为替换解码。

    哈希计算不使用本函数（原始字节哈希见 ``src.tools.contract.hashing``），
    因此回退解码不会影响零写入断言的严密性。
    """
    data = Path(path).read_bytes()
    for bom in _BOMS:
        if data.startswith(bom):
            data = data[len(bom) :]
            break
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def detect_format(text: str) -> NetlistFormat:
    """按内容探测网表格式。

    - 首个非空字符为 ``{`` → 嘉立创EDA JSON 网表；
    - 首个非空行以 ``PROTEL`` 开头 → Protel Netlist 2.0 文本。
    """
    stripped = text.lstrip()
    if not stripped:
        raise UnsupportedNetlistFormatError("网表文件为空，无法识别格式。")
    if stripped.startswith("{"):
        return NetlistFormat.JLC_EDA
    if stripped.splitlines()[0].strip().upper().startswith("PROTEL"):
        return NetlistFormat.PROTEL2
    raise UnsupportedNetlistFormatError(
        "无法识别网表格式（既不是 'PROTEL NETLIST 2.0' 文本，也不是嘉立创EDA JSON）。",
        first_line=stripped.splitlines()[0][:80],
    )


def parse_netlist_text(text: str, source: Path) -> Netlist:
    """按内容探测格式并解析，返回归一化 ``Netlist``。"""
    netlist_format = detect_format(text)
    if netlist_format is NetlistFormat.JLC_EDA:
        return parse_jlc_eda(text, source)
    return parse_protel2(text, source)


def parse_netlist(path: Path) -> Netlist:
    """解析磁盘上的 ``.enet`` 网表文件。"""
    source = Path(path)
    if not source.is_file():
        raise NetlistParseError(
            "网表文件不存在或不是常规文件。",
            path=source.as_posix(),
        )
    try:
        text = read_text(source)
    except OSError as exc:
        raise NetlistParseError(
            "网表文件不可读。",
            path=source.as_posix(),
            os_error=str(exc),
        ) from exc
    return parse_netlist_text(text, source)


def discover_netlist(eprj3_path: Path) -> Path:
    """按 §3.1.1 规则在 ``eprj3_project_dir`` 内确定唯一的 ``.enet`` 网表。"""
    entry = Path(eprj3_path)
    project_dir = entry.parent
    candidates = _scan_netlist_candidates(project_dir)
    if not candidates:
        raise NetlistNotFoundError(
            "工程目录及其 exports/ 子目录下未找到任何 .enet 网表，"
            "请显式传入 --netlist 或先通过 lceda-pro 导出网表。",
            project_dir=project_dir.as_posix(),
            candidates=[],
        )

    schematic_candidates = [path for path in candidates if is_schematic_netlist_name(path.name)]
    if len(schematic_candidates) == 1:
        return schematic_candidates[0]
    if len(schematic_candidates) >= 2:
        raise AmbiguousNetlistCandidatesError(
            "发现多个原理图网表候选，拒绝猜测，请显式配置 netlist_path 或传 --netlist。",
            project_dir=project_dir.as_posix(),
            candidates=_relative_candidates(schematic_candidates, project_dir),
        )

    if len(candidates) == 1:
        return candidates[0]
    raise AmbiguousNetlistCandidatesError(
        "发现多个 .enet 候选，拒绝猜测，请显式配置 netlist_path 或传 --netlist。",
        project_dir=project_dir.as_posix(),
        candidates=_relative_candidates(candidates, project_dir),
    )


def is_schematic_netlist_name(name: str) -> bool:
    """判断文件名是否符合原理图网表命名（``*-Schematic.enet`` / ``schematic.enet``）。"""
    lowered = name.lower()
    return lowered == "schematic.enet" or lowered.endswith("-schematic.enet")


def _scan_netlist_candidates(project_dir: Path) -> list[Path]:
    """扫描工程目录与 ``exports/`` 子目录，返回去重后的候选网表（确定性顺序）。"""
    found: list[Path] = []
    seen: set[str] = set()
    for directory in (project_dir, project_dir / EXPORTS_DIR_NAME):
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir(), key=lambda item: item.name):
            if not path.is_file() or path.suffix.lower() != NETLIST_SUFFIX:
                continue
            if path.name.startswith(".") or path.name.lower().endswith(_BACKUP_SUFFIXES):
                continue
            key = path.as_posix()
            if key in seen:
                continue
            seen.add(key)
            found.append(path)
    return found


def _relative_candidates(candidates: list[Path], project_dir: Path) -> list[str]:
    relative: list[str] = []
    for path in candidates:
        try:
            relative.append(path.relative_to(project_dir).as_posix())
        except ValueError:
            relative.append(path.as_posix())
    return relative
