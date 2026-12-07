# include/ — C/C++ 头文件与引脚契约头目录（占位骨架）

> **当前状态**：TODO（骨架占位，待 Phase 1 落入 ESP-IDF `board_pins.h` 与公共契约头文件）。

## 规范要点

- 遵循 [docs/INTERFACES.md §6](../docs/INTERFACES.md) 的宏命名与格式约定（`#define PIN_<NAME> <int>` / `GPIO_NUM_<int>`）。
- 补丁工具仅允许以最小侵入式 Unified Diff 更新目标引脚数值，严禁破坏无关宏、缩进与注释。
- CI 门禁按语言模式校验本目录及 `examples/` 下全部 `.h` / `.hpp` 头文件：
  - `.h` 默认使用 `gcc -x c -std=c11 -fsyntax-only -Wall -Wextra`；若为 C++ 专用 `.h`，须在文件首 5 行添加标记 `// pincontract:lang=c++` 以启用 `g++ -x c++ -std=c++17`；
  - `.hpp` 统一使用 `g++ -x c++ -std=c++17 -fsyntax-only -Wall -Wextra`；
  - 若头文件依赖 ESP-IDF 宏（如 `GPIO_NUM_*`），CI 会自动传入 `-I tests/fixtures/stub_include`（该桩头目录存在时）。
