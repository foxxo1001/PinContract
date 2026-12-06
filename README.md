# PinContract

**软硬联动「引脚契约」双向同步 AI Agent** — 面向嘉立创EDA（`.eprj3` + 内置 CLI）与嵌入式固件协同开发。

> 参赛项目：嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道

## 项目简介

PinContract 以机器可读的 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**单一事实源（SSOT）**，采用「**确定性工具与校验层 + 大模型语义推理层 + 嘉立创EDA CLI 闭环验收**」架构，解决以下工程痛点：

- **跨层语义审计**：联合解析 `.eprj3`/`.enet` 网表、固件引脚头文件（如 `board_pins.h` / CubeMX `.ioc`）与确定性 MCU 约束库（ESP32-S3 / STM32F103），捕获传统 ERC 查不出来的 Strapping Pin、ADC2-WiFi、非法 AF 复用、电源域越界及总线逻辑错误。
- **HW → FW 自动同步**：基于 `.eprj3` 的 Git Diff 与网表变化自动生成最小侵入式固件头文件补丁、变更单与上板自检代码。
- **FW / 自然语言 → HW 双向改脚**：先查规则库输出合法变更计划（Plan），确认后通过 `lceda-pro` CLI 自动修改原理图网络标号、同步 PCB 飞线并执行原生 ERC 复验，异常自动原子回滚。
- **违规拦截与多模型评测**：对锁定引脚或物理非法请求 100% 拦截追问，并提供多模型统一评测套件。

## 文档索引

- 产品需求文档：[PRD.md](./PRD.md)

## 项目状态

- [x] 完成产品需求文档（PRD v1.0）
- [ ] Milestone 1：`lceda-pro` CLI 桥接验证、`.eprj3`/`.enet` 网表解析器与芯片约束库
- [ ] Milestone 2：跨层语义审计与 `HW → FW` 自动同步闭环
- [ ] Milestone 3：`FW / NL → HW` 双向改脚、原生 ERC 验收与原子回滚
- [ ] Milestone 4：多模型 Benchmark 评测套件、MCP Server 与 Agent Skill 封装
