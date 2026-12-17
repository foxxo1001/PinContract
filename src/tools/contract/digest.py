"""``RawIntegrityDigest`` / ``PostFileHashes`` 采集与相等断言（``docs/INTERFACES.md`` §2.5）。

采集口径固定为**轨道 B（原始字节）**：零写入断言、写前写后比对与回滚验签都依赖它。
目标缺失或不可读时对应哈希填 ``None``（仅在 ``Exit 7`` 如实上报的场景公开出现）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .hashing import raw_file_sha256, tree_digest

HASH_MODE_RAW_BYTES = "raw_bytes"

#: ``RawIntegrityDigest`` 的全部字段（零写入 Raw 型断言逐项比较）
RAW_DIGEST_FIELDS = (
    "hash_mode",
    "contract_sha256",
    "eprj3_tree_sha256",
    "eprj3_file_count",
    "netlist_sha256",
    "firmware_header_sha256",
)

#: ``RawIntegrityDigest`` 与 ``PostFileHashes`` 共有的 5 个度量字段（Post 型断言只比这些）
MEASURED_FIELDS = (
    "contract_sha256",
    "eprj3_tree_sha256",
    "eprj3_file_count",
    "netlist_sha256",
    "firmware_header_sha256",
)


@dataclass(frozen=True)
class IntegrityTargets:
    """采集摘要所需的四个受保护制品位置（ ``contract`` 在 ``init`` 新建模式下为 ``None``）。"""

    eprj3_project_dir: Path | None = None
    netlist_path: Path | None = None
    firmware_header: Path | None = None
    contract_path: Path | None = None

    def digest(self) -> dict[str, Any]:
        return raw_integrity_digest(
            eprj3_project_dir=self.eprj3_project_dir,
            netlist_path=self.netlist_path,
            firmware_header=self.firmware_header,
            contract_path=self.contract_path,
        )

    def post(self, integrity_anomalies: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return post_file_hashes(
            eprj3_project_dir=self.eprj3_project_dir,
            netlist_path=self.netlist_path,
            firmware_header=self.firmware_header,
            contract_path=self.contract_path,
            integrity_anomalies=integrity_anomalies,
        )


def raw_integrity_digest(
    *,
    eprj3_project_dir: Path | None = None,
    netlist_path: Path | None = None,
    firmware_header: Path | None = None,
    contract_path: Path | None = None,
) -> dict[str, Any]:
    """采集写前/只读场景的原始字节摘要 ``RawIntegrityDigest``。"""
    tree_hash, file_count = _tree_digest(eprj3_project_dir)
    return {
        "hash_mode": HASH_MODE_RAW_BYTES,
        "contract_sha256": _safe_raw_sha(contract_path),
        "eprj3_tree_sha256": tree_hash,
        "eprj3_file_count": file_count,
        "netlist_sha256": _safe_raw_sha(netlist_path),
        "firmware_header_sha256": _safe_raw_sha(firmware_header),
    }


def post_file_hashes(
    *,
    eprj3_project_dir: Path | None = None,
    netlist_path: Path | None = None,
    firmware_header: Path | None = None,
    contract_path: Path | None = None,
    integrity_anomalies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """采集写后摘要 ``PostFileHashes``（在 ``RawIntegrityDigest`` 基础上多一个异常清单）。"""
    digest = raw_integrity_digest(
        eprj3_project_dir=eprj3_project_dir,
        netlist_path=netlist_path,
        firmware_header=firmware_header,
        contract_path=contract_path,
    )
    digest["integrity_anomalies"] = list(integrity_anomalies or [])
    return digest


def raw_digests_equal(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """Raw 型零写入断言（``audit`` / ``guardrail``）：全部 6 个字段逐项相等。"""
    return all(before.get(field) == after.get(field) for field in RAW_DIGEST_FIELDS)


def digests_equivalent(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """Post 型零写入断言（``sync`` / ``remap`` / ``init``）。

    仅比较两者共有的 5 个度量字段，并要求 ``hash_mode == "raw_bytes"`` 且
    ``integrity_anomalies == []``（v1.2 明确：不得要求两个对象整体相等）。
    """
    if after.get("integrity_anomalies") != []:
        return False
    if before.get("hash_mode") != HASH_MODE_RAW_BYTES:
        return False
    if after.get("hash_mode") != HASH_MODE_RAW_BYTES:
        return False
    return all(before.get(field) == after.get(field) for field in MEASURED_FIELDS)


def _tree_digest(eprj3_project_dir: Path | None) -> tuple[str | None, int]:
    if eprj3_project_dir is None:
        return None, 0
    tree_path = Path(eprj3_project_dir)
    if not tree_path.is_dir():
        return None, 0
    return tree_digest(tree_path, semantic=False)


def _safe_raw_sha(path: Path | None) -> str | None:
    if path is None:
        return None
    file_path = Path(path)
    if not file_path.is_file():
        return None
    try:
        return raw_file_sha256(file_path)
    except OSError:
        return None
