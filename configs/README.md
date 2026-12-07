# configs/ — 芯片约束库与基线配置目录（占位骨架）

> **当前状态**：TODO（骨架占位，待 Phase 1 落入 ESP32-S3 确定性 YAML 约束库与 JSON Schema）。

## 规划内容与规范

- `configs/mcu/esp32_s3_generic.yaml`：ESP32-S3 通用芯片级引脚复用矩阵与规则库（Schema 见 [docs/INTERFACES.md §4](../docs/INTERFACES.md)）。
- `configs/mcu/esp32_s3_n16r8.yaml`：继承通用规则并叠加 Octal PSRAM（GPIO35~37）占用约束。
- `configs/pin_contract.template.yaml`：`pin_contract.yaml` v1.0 模板（Schema 见 [docs/INTERFACES.md §3](../docs/INTERFACES.md)）。
- `configs/schemas/`：供 CI `yaml-schema` 门禁校验的 Schema 定义文件。
- **安全红线**：禁止提交含真实密钥的 `.env`；仅允许提交脱敏配置模板。
