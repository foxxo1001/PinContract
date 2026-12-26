# README 冷启动复测（T5.1 · 离线确定性验收）

- 复测日期：2026-12-26（17:33–17:50，UTC+8）
- 复测环境：Windows 11 · Python 3.14.5（`<python>`）· Git Bash（MINGW64）· pip 26.x（可访问 PyPI）
- 被测快照：工作区副本（基准提交 `2d1717f` + 复测时刻工作区未提交改动，含 T4 并行改动：`docs/`、`tests/audit/`、`tests/guardrail/`、`tests/constraints/`、`configs/mcu/`、`configs/schemas/`、`README.md`、`AGENTS.md`、`LICENSE`）
- 复测方式：把工作区复制到全新临时目录 `<tmp>/coldstart`（排除 `.git/`、`tmp/`、`venv/`、`.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`.pincontract_snapshots/`、`LiIon-555-Breathing-Light/`、`.pi/`、`.loop-workflow/`、`eval/runs/`，保留已跟踪的 `eval/report.md`）。**冷启动复测时未在仓库内执行任何刷新 `eval/report.md` 的命令**（该时点 `git diff eval/report.md` 为空）；随后 2026-12-26 18:24 另行在仓库运行 `run_eval.py` 刷新了 [`report.md`](./report.md)（最终提交形态以 git diff 为准）。
- 快照时点说明：复制发生在 2026-12-26 约 17:33（UTC+8）；此后并行任务（T4）继续新增/改动的文件（如 `examples/esp32s3-real/`、`scripts/real_eda_js/`、`src/tools/lceda/*`）**不在本次冷启动副本内**，复测结论对这些后续改动不构成保证。
- 本文件只承诺离线确定性复测结论，不代表真机 EDA 或宿主全案例通过；宿主冒烟见 [`hosts.md`](./hosts.md)。

> **偏差声明**：本机无外网 `git clone` 需求，采用「工作区复制」等价于刚 clone 的仓库（真实 clone 不会带 `tmp/`、`LiIon-555-Breathing-Light/`、`eval/runs/`，本次均已排除）。README 未提示创建虚拟环境；为避免污染本机全局 Python，在副本内先用 `python -m venv .venv` 新建干净虚拟环境（5.8s），再逐条执行 README 的「一键复现」命令，命令本身未改。

## 1. 一键复现逐条结果

| # | README 命令（在副本根目录执行） | 退出码 | 实测墙钟 | 输出摘要 | 与 README 一致性 |
| :-: | :--- | :-: | :-: | :--- | :--- |
| 0 | `python -m venv .venv`（README **未列**，本机为隔离全局环境而加） | 0 | 5.8s | 新建空 venv（Python 3.14.5） | 建议 README 补 venv 步骤 |
| 1 | `.venv/Scripts/python.exe -m pip install -e ".[dev]"` | 0 | 29.4s | 从 PyPI 安装 `pincontract 0.1.0`（editable，`src` → `pincontract` 包）+ `pytest 9.2.0`、`ruff 0.17.8`、`PyYAML 6.0.5`、`jsonschema 4.26.0` 等；`Successfully installed` 14 个包 | 命令与 README 一致（README 写 `python -m pip install -e ".[dev]"`，用 venv 的 python 等价执行）。注意 README 备选的 `pip install -e .` **不含** `pytest/ruff`，照抄该备选会在第 2/3 步缺命令 |
| 2 | `.venv/Scripts/python.exe -m pytest -q` | 0 | 107.9s（pytest 自报 `232 passed in 107.20s`） | `232 passed`，无 skip/fail；覆盖 `tests/audit`、`tests/guardrail`、`tests/remap`、`tests/rollback`、`tests/sync`、`tests/constraints` 等 | 通过，但耗时 **107s**，与 README 注释「约 70s」不符（约 1.5 倍） |
| 3 | `.venv/Scripts/python.exe -m ruff check .` | 0 | 0.34s | `All checks passed!` | 与 README 一致 |
| 4 | `.venv/Scripts/python.exe scripts/run_eval.py`（默认刷新副本 `eval/report.md`） | 0 | 26.5s（首跑）/ 26.9s（复跑，`PYTHONUTF8=1`） | 13 个用例全部 `[PASS]`；`offline acceptance: PASS (26.2s / 26.6s)`；D1 2/2、D2a 2/2、D2b 1/1（`offline-simulated`）、D3 3/3、D4 5/5 | 行为一致；README 正文写「D1 2/2、**D2a 1/1**、D2b 1/1、D3 3/3、D4 5/5」与实际报告 **D2a 2/2**（`case2` + `case_sync_exit8`）不一致，见 §3 建议 |
| 5 | `.venv/Scripts/python.exe scripts/check_doc_links.py` | 0 | 0.61s | `checked 27 markdown files; broken links/anchors: 0`（副本无 `.git`，走目录遍历；仓库内走 `git ls-files` 同样 27 个 md，同样 0 断链） | 与 README 一致 |

原始日志摘录：`eval/evidence/coldstart/`（[pytest.txt](./evidence/coldstart/pytest.txt)、[ruff.txt](./evidence/coldstart/ruff.txt)、[doclinks.txt](./evidence/coldstart/doclinks.txt)、[run_eval_utf8.txt](./evidence/coldstart/run_eval_utf8.txt)）。

### 1.1 `run_eval.py` 恢复报告与本仓库 `eval/report.md` 的差异核对

两次运行均在**副本**内生成 `eval/report.md`。与仓库内 2026-12-24 的 [`report.md`](./report.md) 逐行比对（`diff` 从「分维度结果」到文末）：

- 各维度通过数与检查项数量完全一致（D1 2/2、D2a 2/2、D2b 1/1、D3 3/3、D4 5/5），`失败明细：无`；
- 差异仅为：每步耗时数字（如 `case0` 0.99s→0.83s）、生成时间戳、`eval/runs/local/<timestamp>` 目录名、以及 `case_sync_exit8` 的随机 `delegated_plan_id`（`0147698a76b15bb2`→`147dbbaded7accb2`）。
- 结论：一键验收断言在当前工作区快照下可复现，报告内容与仓库现存报告等效。

## 2. README「手工分步体验」与 skill 安装复测

在副本内按 README 步骤复制 `examples/esp32s3-demo` 到 `tmp/demo`，把 `.venv/Scripts` 加入 PATH（`pincontract` 控制台入口），逐条执行（bash 等价命令，参数同 README）：

| 命令 | 退出码 | 实测结果 | 与 README 一致性 |
| :--- | :-: | :--- | :--- |
| `pincontract audit --constraints-dir ../../configs/mcu --format json` | 0 | `status=ok`，`summary`: `total_signals=7, aligned=7, p0_count=0, p1_count=0, p2_count=0`，`writes_performed=false` | 一致（「Exit 0，0 findings，零写入」） |
| `pincontract guardrail --constraints-dir ../../configs/mcu --signal status_led --to-pin GPIO0 --format json` | 4 | `status=blocked`，`decision=BLOCK`，`blocked_by=[ESP32S3_LOCKED_PIN, ESP32S3_STRAPPING_PIN]`，`writes_performed=false`；**stdout 为完整 JSON，stderr 另有一行中文错误摘要** `[pincontract] error: guardrail: GUARDRAIL_BLOCKED: ...` | 一致（Exit 4、零写入）；但 stderr 有一行非 JSON 文本，宿主若合并两流解析 JSON 会失败，见 §3 |
| `pincontract remap --constraints-dir ../../configs/mcu --signal status_led --target-pin auto --request "把状态灯换到安全空闲脚" --format json` | 0 | `status=dry_run`，`plan_id=4444a60cd24b21ce`，`plan.from_pin=GPIO4`，`plan.to_pin=GPIO2`，`writes_performed=false`，未写工程/固件/基线 | 一致（「Exit 0 dry_run，输出 Plan 与 plan_id（不写工程）」）；预览会在计划缓存目录写入 Plan 缓存文件（非受保护制品，README 未提但 SKILL.md 已写明） |
| `pincontract.exe --help` / `python -m pincontract --help` / `python -m src --help` | 0 / 0 / 0 | 三种入口均打印同一 usage（`{audit,sync,remap,guardrail,init}`） | 一致（README 提到「也支持 `python -m pincontract`」「未安装控制台入口时把 pincontract 换成 python -m src」） |
| `.venv/Scripts/python.exe scripts/install_skill.py --scope project --cwd <新工程>` | 0 | `ok=true, scope=project, mode=copy`，目标 `<工程>/.agents/skills/pincontract/{SKILL.md, references/exit-codes.md, references/remap-plan.md}` 共 3 个文件 | 一致 |
| `scripts/install_skill.py --scope user --home <假 HOME> --brand-dirs`（用 `--home` 指向临时目录，**未触碰真实用户目录**） | 0 | 复制到 5 个落点：`<home>/.agents/skills/pincontract`、`.codex/skills/`、`.kimi/skills/`、`.zcode/skills/`、`.dsh/skills/` | 一致（与 §5.3 表一致） |

## 3. 发现的问题与建议 README / 文档修改文字

> 以下均为**建议**，本任务只允许写 `eval/`，未修改 `README.md`、`docs/` 等文件，请协调者合并。

1. **README 实测计数笔误**（真实不一致，非文字风格问题）：`README.md` 一键复现段末句写「**D1 2/2、D2a 1/1、D2b 1/1（EDA 为 `offline-simulated`）、D3 3/3、D4 5/5 全部 PASS**」，但 [`report.md`](./report.md) 与本次复跑均为 **D2a 2/2**（`case2` + `case_sync_exit8`）。
   建议文字（README「一键复现」第 89 行）：
   > 本次实测：**D1 2/2、D2a 2/2（含 `case_sync_exit8`）、D2b 1/1（EDA 为 `offline-simulated`）、D3 3/3、D4 5/5 全部 PASS**。

2. **pytest 耗时注释过时**：实测 232 passed / 107s，README 注释「约 70s」。
   建议文字（README「一键复现」第 83 行）：
   > `python -m pytest -q                    # 纯确定性单测（本机实测 232 passed，约 100–110s）`

3. **README 未提示虚拟环境，且 `pip install -e .` 备选缺 dev 依赖**：`.[dev]` 才有 `pytest`/`ruff`；若照抄「或 pip install -e .」且本机无 pytest/ruff，第 2/3 步会失败。
   建议在 README「一键复现」代码块前加一行并调整注释：
   > 建议先在仓库根目录创建并激活隔离环境：`python -m venv .venv`（Windows 激活 `.venv\Scripts\activate`）。
   > `python -m pip install -e ".[dev]"      # 必须带 [dev] 才有 pytest/ruff；仅运行 pincontract 时可用 pip install -e .`

4. **Windows 重定向输出编码乱码**：`scripts/run_eval.py` 的 `[PASS]` 中文行在 Windows 重定向到文件/管道时按 cp936 写出，直接打开日志是乱码（`report.md`、`stdout.json` 仍为 UTF-8 正常）；加 `PYTHONUTF8=1` 后中文正常。建议：
   - README 一键复现处注明：`# Windows 若重定向日志出现中文乱码，请设置 PYTHONUTF8=1`；或
   - 脚本侧（由代码车道处理，非本任务范围）：在 `scripts/run_eval.py` 开头 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` 或提示用户设置 `PYTHONUTF8=1`。

5. **JSON 模式下 stderr 仍有非 JSON 文本**：`--format json` 时 Exit 4 会在 stderr 打印一行 `[pincontract] error: guardrail: GUARDRAIL_BLOCKED: ...`。stdout 是干净 JSON。SKILL.md 已声明「退出码 0 的 `--help` 是唯一非 JSON 输出」，但 stderr 告警行属正常诊断，宿主不应合并流。建议在 README「手工分步体验」或 SKILL.md 的宿主调用约定补一句：
   > 调用 `pincontract ... --format json` 时只解析 stdout；stderr 仅作诊断，可能含一行人类可读错误摘要。

6. **`--constraints-dir` 的 Schema 定位依赖 cwd**（本次宿主冒烟中发现）：把 `configs/mcu` 单独复制到临时工程、而没同时带 `configs/schemas/mcu_constraints.schema.json` 时，`audit` 返回 `Exit 10 CONSTRAINTS_NOT_FOUND`（错误消息 `找不到芯片约束库 JSON Schema`，`searched` 为 `<cwd>/configs/schemas/...` 与 `<cwd>/configs/mcu/schemas/...`）。建议 README / SKILL.md 的宿主使用说明补一句：
   > 在外部工程使用 `configs/mcu` 时请保留 `configs/` 目录结构（`configs/mcu` + `configs/schemas` 同级），或将 `--constraints-dir` 指向仓库内完整 `configs/mcu`（同时保留 `<cwd>/configs/schemas` 可见，或按 `CONSTRAINTS_NOT_FOUND.searched` 提示补齐）。

7. **`syntax_only` 校验依赖仓库内 `tests/fixtures/stub_include`**：`src/tools/remap/engine.py` 的 `_stub_include_dir()` 以包路径 `parents[3]/tests/fixtures/stub_include` 定位 stub 头文件。editable 安装/仓库内正常；若将来以非 editable wheel 安装到仓库外，该目录不存在会静默去掉 `-I`，包含 `driver/gpio.h` 的固件头可能因此校验失败。建议（代码/文档车道）：要么把 stub include 作为包数据分发，要么在 `docs/INTERFACES.md` 的 `--verify-mode syntax_only` 说明中标注「依赖仓库 `tests/fixtures/stub_include`」。

## 4. 结论

- 在当前工作区快照上，严格按根 `README.md`「一键复现（离线确定性验收）」的 5 条命令 **全部退出码 0**：`pip install -e ".[dev]"` → `pytest`（232 passed）→ `ruff check .`（All checks passed）→ `run_eval.py`（13/13 PASS，26.5s，刷新副本报告与仓库报告等效）→ `check_doc_links.py`（27 md，0 断链）；`install_skill.py --scope project` 与手工分步体验（audit Exit 0 / guardrail Exit 4 / remap 预览 Exit 0 dry_run）均与 README 一致。
- 不一致项均为文档级：README 的 D2a 计数（1/1 应为 2/2）、pytest 耗时注释（70s 应为 ~107s）、缺 venv 提示与 `.[dev]` 依赖说明、Windows 重定向编码；另有 3 条工程观察（stderr 诊断行、Schema 定位、stub_include 打包）建议同步到接口文档。
- 本复测**未**验证真机 `lceda-pro` Case 3、真实 `.eprj3` 与 ESP-IDF `idf.py build`；这些仍在 `docs/TEST_PLAN.md` 与 README「真实性边界与未验证项」中列为未验证。
