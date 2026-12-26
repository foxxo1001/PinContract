# configs/ — 芯片约束库与基线配置目录

> **当前状态**：ESP32-S3 确定性约束库（2 个 profile）与两类字段级 JSON Schema 均已落位；
> CI `yaml-schema` 门禁对 `configs/mcu/*.yaml` 与 `examples/**/pin_contract*.yaml` 做**真实字段级校验**。
> 基线样例由 `pincontract init` 生成并人工补充角色/约束后落在 [examples/esp32s3-demo/pin_contract.yaml](../examples/esp32s3-demo/pin_contract.yaml)（无独立模板文件）。

## 已落位文件

| 文件 | 作用 |
| :--- | :--- |
| `schemas/mcu_constraints.schema.json` | `configs/mcu/*.yaml` 的字段级契约（JSON Schema draft 2020-12），逐字段对应 [docs/INTERFACES.md §4](../docs/INTERFACES.md)：顶层结构 §4.1、`PinSpec` 结构化复用矩阵 §4.2、`extends` 合并语义 §4.2、`AuditRuleSpec` 条件键与固定优先级 §4.3 |
| `mcu/esp32_s3_generic.yaml` | ESP32-S3 通用芯片级规则（根 profile，`GPIO0`~`GPIO48` 全 49 键矩阵 + 规则 1~4、6~11） |
| `mcu/esp32_s3_n16r8.yaml` | ESP32-S3-WROOM-1-N16R8 变体（`extends` 通用 profile，覆盖 `GPIO33`~`GPIO37` 为 Octal PSRAM 占用并追加规则 5） |

## 已落位 Schema 与样例

- `schemas/pin_contract.schema.json`：`pin_contract.yaml` v1.0 字段级 Schema（见 [docs/INTERFACES.md §3](../docs/INTERFACES.md)）。
- 样例基线：[examples/esp32s3-demo/pin_contract.yaml](../examples/esp32s3-demo/pin_contract.yaml)（7 信号健康基线，`audit` Exit 0）。
- **安全红线**：禁止提交含真实密钥的 `.env`；仅允许提交脱敏配置模板。

## 约束库设计约定（下游约束引擎按此消费）

- **规则全部数据化**：Strapping（GPIO0/3/45/46）、Flash（GPIO26~GPIO32）、Octal PSRAM（N16R8 的 GPIO33~GPIO37）、USB-JTAG（GPIO19/20）、ADC2 与 Wi-Fi 冲突、`GPIO46` 仅输入、电源/地网络保护均出自本目录 YAML，业务代码不得再硬编码引脚限制。
- **作用端分流**：`from_pin_and_net`（锁定脚、电源/地）迁出与迁入双端拦截；`target_pin_only`（Strapping / Flash / PSRAM / 不可用脚 / 仅输入 / ADC2 / USB-JTAG）只拦迁入——保证「从 GPIO45 这类 Strapping 脚安全迁出」不被误拦。
- **Strapping 脚不进 `default_locked_pins`**：避免被当成 `from_pin_and_net` 锁定脚而阻碍合法迁出；迁入端由规则 `ESP32S3_STRAPPING_PIN` 拦截（可用 `signal.constraints.allow_strapping` 显式豁免）。
- 每条规则均附 `datasheet_section`（数据手册 / TRM / IDoc 章节）与固定 `priority`，Schema 对这 11 条标准 `rule_id` 的 `priority`/`severity`/`guardrail_action`/`scope_target`/`category` 做 `const` 校验，防止下游静默漂移。

## 本地校验（与 CI 同源）

CI 的 `yaml-schema` 作业会对 `configs/` 与 `examples/` 下所有 YAML 做字段级校验。本地等价命令：

```bash
python -m pip install --upgrade pyyaml jsonschema
python - <<'PY'
import json, pathlib, yaml, jsonschema
schema = json.loads(pathlib.Path("configs/schemas/mcu_constraints.schema.json").read_text(encoding="utf-8"))
validator = jsonschema.validators.validator_for(schema)(schema)
for f in sorted(pathlib.Path("configs/mcu").glob("*.yaml")):
    validator.validate(yaml.safe_load(f.read_text(encoding="utf-8")))
    print(f"[OK] {f}")
PY
```
