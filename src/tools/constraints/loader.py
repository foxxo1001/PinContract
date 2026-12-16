"""ESP32-S3 芯片约束库加载器（``docs/INTERFACES.md`` §4；数据与 Schema 已随 PR #5 落位）。

- 逐个 profile 文件先过字段级 JSON Schema（与 CI ``yaml-schema`` 门禁同一把尺子），再做 ``extends`` 合并；
- 合并语义（§4.2）：``pins`` 按键深合并（``gpio_matrix_routable`` 按外设键覆盖、``dedicated_functions``
  按 ``(peripheral, role)`` 合并）；``rules`` 按 ``rule_id`` 合并后按 ``priority`` 升序；
  ``default_locked_pins`` 按 ``mcu_pin`` 合并；``power_ground_nets.protected_patterns`` 取并集；
- 规则一律来自 YAML 数据，引擎不得硬编码任何引脚判定。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from ..contract.errors import ConstraintsNotFoundError
from ..contract.hashing import canonical_json_sha256, utf8_sorted
from ..contract.paths import to_posix

SCHEMA_NAME = "mcu_constraints.schema.json"


@dataclass(frozen=True)
class Profile:
    """已合并、已校验的有效约束 profile。"""

    name: str
    version: str
    family: str
    datasheet_ref: dict[str, Any]
    power_ground_nets: dict[str, Any]
    default_locked_pins: tuple[dict[str, Any], ...]
    pins: dict[str, dict[str, Any]]
    rules: tuple[dict[str, Any], ...]
    #: 合并后有效 profile 的规范 JSON SHA-256（``plan_canonical.constraints_sha256``，见 INTERFACES §2.3）。
    sha256: str
    #: 合并后的完整有效 profile 文档（供调试输出与哈希复核）。
    document: dict[str, Any]
    #: 参与合并的 profile 名（子在前、祖先在后）。
    sources: tuple[str, ...]

    @property
    def protected_patterns(self) -> tuple[str, ...]:
        return tuple(self.power_ground_nets.get("protected_patterns") or ())

    def pin(self, mcu_pin: str) -> dict[str, Any] | None:
        return self.pins.get(mcu_pin)

    def locked_pin_entry(self, mcu_pin: str) -> dict[str, Any] | None:
        for entry in self.default_locked_pins:
            if entry.get("mcu_pin") == mcu_pin:
                return entry
        return None


def schema_candidates(constraints_dir: Path) -> list[Path]:
    base = Path(constraints_dir).resolve()
    return [
        base.parent / "schemas" / SCHEMA_NAME,
        base / "schemas" / SCHEMA_NAME,
        base / SCHEMA_NAME,
    ]


def find_schema(constraints_dir: Path) -> Path:
    for candidate in schema_candidates(constraints_dir):
        if candidate.is_file():
            return candidate
    raise ConstraintsNotFoundError(
        "找不到芯片约束库 JSON Schema。",
        schema=SCHEMA_NAME,
        searched=[to_posix(p) for p in schema_candidates(Path(constraints_dir))],
    )


def load_schema(constraints_dir: Path) -> tuple[dict[str, Any], Any]:
    schema_path = find_schema(constraints_dir)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator_cls = jsonschema.validators.validator_for(schema)
    validator_cls.check_schema(schema)
    return schema, validator_cls(schema)


def validate_profile_document(document: Any, validator: Any) -> list[str]:
    """返回字段级 Schema 错误（空列表表示通过）。"""
    if not isinstance(document, Mapping):
        return ["<root>: 顶层必须是映射对象。"]
    return [
        f"{'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
        for error in sorted(validator.iter_errors(document), key=lambda item: list(item.path))
    ]


def load_profile(
    constraints_dir: Path | str,
    profile: str,
    *,
    validator: Any | None = None,
    documents: Mapping[str, dict[str, Any]] | None = None,
) -> Profile:
    """加载并合并 ``<constraints_dir>/<profile>.yaml``（含全部 ``extends`` 祖先）。"""
    base = Path(constraints_dir).resolve()
    if validator is None:
        _schema, validator = load_schema(base)

    chain: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    current: str | None = profile
    while current is not None:
        if current in seen:
            raise ConstraintsNotFoundError(
                "约束 profile 的 extends 链存在循环。", profile=profile, cycle=sorted(seen | {current})
            )
        seen.add(current)
        if documents is not None and current in documents:
            document = dict(documents[current])
        else:
            path = base / f"{current}.yaml"
            if not path.is_file():
                raise ConstraintsNotFoundError(
                    "找不到芯片约束 profile 文件。", profile=current, resolved=to_posix(path)
                )
            try:
                document = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
            except yaml.YAMLError as exc:
                raise ConstraintsNotFoundError(
                    "约束 profile 不是合法 YAML。", profile=current, yaml_error=str(exc)
                ) from exc
        errors = validate_profile_document(document, validator)
        if errors:
            raise ConstraintsNotFoundError(
                "约束 profile 未通过字段级 Schema 校验。", profile=current, schema_errors=errors
            )
        chain.append((current, document))
        current = document.get("extends")

    merged: dict[str, Any] = dict(chain[-1][1])
    merged["extends"] = None
    for _name, child in reversed(chain[:-1]):
        merged = merge_profiles(child, merged)
    merged["extends"] = None

    return Profile(
        name=profile,
        version=str(merged["version"]),
        family=str(merged["family"]),
        datasheet_ref=dict(merged.get("datasheet_ref") or {}),
        power_ground_nets=dict(merged.get("power_ground_nets") or {}),
        default_locked_pins=tuple(merged.get("default_locked_pins") or ()),
        pins=dict(merged.get("pins") or {}),
        rules=tuple(merged.get("rules") or ()),
        sha256=canonical_profile_sha256(merged),
        document=merged,
        sources=tuple(name for name, _ in chain),
    )


def merge_profiles(child: Mapping[str, Any], parent: Mapping[str, Any]) -> dict[str, Any]:
    """按 §4.2 把子 profile 叠加到已解析的父 profile 上。"""
    merged: dict[str, Any] = dict(parent)
    for key, value in child.items():
        if key in ("pins", "rules", "default_locked_pins", "power_ground_nets"):
            continue
        merged[key] = value

    # pins：按键深合并
    pins: dict[str, Any] = dict(parent.get("pins") or {})
    for pin_name, child_pin in (child.get("pins") or {}).items():
        pins[pin_name] = _merge_pin(pins.get(pin_name), child_pin)
    merged["pins"] = dict(sorted(pins.items(), key=lambda item: _gpio_order(item[0])))

    # rules：按 rule_id 合并（同 id 整条覆盖、新 id 追加），合并后按 priority 升序
    rules_by_id: dict[str, Any] = {rule["rule_id"]: rule for rule in parent.get("rules") or []}
    for rule in child.get("rules") or []:
        rules_by_id[rule["rule_id"]] = rule
    merged["rules"] = sorted(
        rules_by_id.values(), key=lambda rule: (int(rule["priority"]), str(rule["rule_id"]))
    )

    # default_locked_pins：按 mcu_pin 合并（同脚覆盖、新脚追加）
    locked_by_pin: dict[str, Any] = {
        entry["mcu_pin"]: entry for entry in parent.get("default_locked_pins") or []
    }
    for entry in child.get("default_locked_pins") or []:
        locked_by_pin[entry["mcu_pin"]] = entry
    merged["default_locked_pins"] = sorted(
        locked_by_pin.values(), key=lambda entry: _gpio_order(entry["mcu_pin"])
    )

    # power_ground_nets：protected_patterns 取并集（UTF-8 字典序），其余键子覆盖
    power = dict(parent.get("power_ground_nets") or {})
    child_power = child.get("power_ground_nets") or {}
    patterns = set(power.get("protected_patterns") or []) | set(child_power.get("protected_patterns") or [])
    power.update({k: v for k, v in child_power.items() if k != "protected_patterns"})
    power["protected_patterns"] = utf8_sorted(patterns)
    merged["power_ground_nets"] = power
    return merged


def canonical_profile_sha256(merged: Mapping[str, Any]) -> str:
    """有效 profile 的规范 JSON SHA-256（UTF-8、``sort_keys``、紧凑分隔符；``extends`` 恒为 ``null``）。"""
    projection = {key: value for key, value in merged.items()}
    projection["extends"] = None
    return canonical_json_sha256(projection)


def _merge_pin(parent_pin: Any, child_pin: Any) -> dict[str, Any]:
    if not isinstance(parent_pin, Mapping):
        return dict(child_pin)
    merged = dict(parent_pin)
    for key, value in child_pin.items():
        if key == "peripheral_matrix" and isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            matrix = dict(merged[key])
            child_matrix = dict(value)
            routable = dict(matrix.get("gpio_matrix_routable") or {})
            routable.update(child_matrix.get("gpio_matrix_routable") or {})
            matrix["gpio_matrix_routable"] = routable
            dedicated = _merge_dedicated(
                matrix.get("dedicated_functions") or [], child_matrix.get("dedicated_functions") or []
            )
            matrix["dedicated_functions"] = dedicated
            for other, other_value in child_matrix.items():
                if other not in ("gpio_matrix_routable", "dedicated_functions"):
                    matrix[other] = other_value
            merged[key] = matrix
            continue
        merged[key] = value
    return merged


def _merge_dedicated(parent: list[Any], child: list[Any]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str], dict[str, Any]] = {
        (item["peripheral"], item["role"]): dict(item) for item in parent
    }
    for item in child:
        by_key[(item["peripheral"], item["role"])] = dict(item)
    return [by_key[key] for key in sorted(by_key)]


def _gpio_order(pin_name: str) -> tuple[int, str]:
    digits = "".join(ch for ch in pin_name if ch.isdigit())
    return (int(digits) if digits else 10**6, pin_name)


__all__ = [
    "Profile",
    "canonical_profile_sha256",
    "find_schema",
    "load_profile",
    "load_schema",
    "merge_profiles",
    "validate_profile_document",
]

