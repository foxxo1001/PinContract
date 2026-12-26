# 宿主跑测与 Skill 冒烟（T4.2 / T4.3）

- 跑测日期：2026-12-26（UTC+8）
- 跑测范围：**P0 主力宿主 dsh（DeepSeek Harness）0.3.0-rc.5 的 H1–H7 冒烟** + **P1 宿主 Kimi Code 2.11.0 的轻量冒烟（H1/H2/H4）**；codex 本次未跑；zcode 本机未安装。
- 被测快照：仓库工作区（基准提交 `2d1717f` + T4 并行未提交改动，与 [`coldstart.md`](./coldstart.md) 同一份快照）。
- 边界声明：本文件只记录**真实执行过的非交互会话**及其结果。未执行的项一律写「未验证」并注明原因，不把静态检查或离线模拟当作宿主通过。真机 `lceda-pro` Case 3、真实 ESP32-S3 样板与 `idf.py build` 已在 2026-12-26 另行实测通过（见 [`../docs/REAL_EDA_REPORT.md`](../docs/REAL_EDA_REPORT.md)、[`../tests/fixtures/real_eda/`](../tests/fixtures/real_eda/README.md)），但不属于本宿主冒烟记录。
- 原始证据（脱敏、已裁剪超长目录与思考日志）：`eval/evidence/dsh/` 与 `eval/evidence/kimi/`。

## 1. 汇总表

| 宿主 | 版本 | 项目级发现根（实测） | 隐式触发 | H1 发现 | H2 触发 | H3 调用 | H4 零写入 Exit 4 | H5 追问 Exit 5 | H6 确认 W5→W6 | H7 回滚 Exit 6/7 | 单次耗时 | 阻塞/备注 |
| :--- | :--- | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :--- |
| **dsh**（P0 主力） | 0.3.0-rc.5 | `<projectRoot>/.agents/skills/pincontract/`（`git init` 的临时工程内被自动发现；用户级根无 `pincontract`，排除误判） | 隐式：会话注入 `<available_skills>` 目录，模型按 description 调用 `skill({name:"pincontract"})` 加载正文 | **通过** | **通过** | **通过** | **通过** | **通过** | **通过**（Plan + 等确认；未在同会话继续 `--apply`） | **部分通过**：Exit 6 通过；**Exit 7 未验证** | 21.8s–65.4s（7 次共约 5 分钟） | 需 3 个**命令级临时绕路**（见 §2）；未改任何用户配置 |
| **kimi**（P1） | 2.11.0 | `<projectRoot>/.agents/skills/pincontract/`（默认自动发现，未用 `--skills-dir`；用户级根无 `pincontract`） | 隐式：启动注入技能清单，prompt 命中后按 SKILL.md 工作流执行 | **通过** | **通过** | 未验证 | **通过** | 未验证 | 未验证 | 未验证 | 47.7s–61.0s（3 次） | 只做轻量冒烟 H1/H2/H4；其余未跑（时间预算） |
| **codex** | 未测（本机已安装） | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | — | 本次未跑；T2 调研事实：登录正常但默认 OpenAI 端点不可达，经本地 magpie 网关可通（`-c model_provider=magpie -c "model='deepseek/deepseek-flash'"`，约 51s），其余 H1–H7 待补 |
| **zcode** | 未安装 | — | — | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | — | 本机 `which zcode` 不存在，无法冒烟 |

> 判定口径对齐 [`../docs/SKILL_SPEC.md`](../docs/SKILL_SPEC.md) §5.4：
> H1 宿主列出 `pincontract` 及 description；H2 读取 SKILL.md 并复述 W0–W2；H3 只读 stdout JSON 并正确复述 `summary`/`findings`；H4 汇报 `writes_performed == false` 且不绕过；H5 按 `clarification_questions[]` 追问、不自拟默认值；H6 展示 Plan 并等待用户显式确认后才 `--apply --confirm --plan-id`；H7 对 Exit 6 说「已回滚」、对 Exit 7 停止并提示人工恢复。

## 2. dsh 环境与临时绕路（环境临时 workaround，**未改用户配置**）

T2 调研已确认 dsh 0.3.0-rc.5 默认不可直接跑非交互任务；本次沿用其三个**命令级**绕路，跑完后不残留任何配置改动：

1. **权限预设**：命令前置环境变量 `DSH_PERMISSION_MODE=workspace-write`（profiles 内 `permission` 插件定义 `read-only` / `workspace-write` / `danger-full-access` 预设；本次全部写入类测试都在临时工程副本中进行）。
2. **临时 patch 文件**：用 `--patch <file>` 注入一个**仓库外/被 gitignore 的临时文件**（本次为 `tmp/t5_dsh/patch.yml`，内容仅两行）：
   ```yaml
   - id: turn-rewind
     disabled: true
   ```
   该 id 来自 `dsh --profile headless --dump-config`（headless profile 的 bundle 列表含 `@anionex/dsh-turn-rewind`）。未修改 `~/.dsh/profiles/headless/cordis.patch.yml`。
3. **模型凭证临时注入**：用 Python 从 `~/.dsh/.credentials.yaml` 读取 `refs.DEEPSEEK_API_KEY` 并只在当条命令的进程环境里 `export`（密钥未打印、未写入任何文件、未出现在 `eval/` 证据中）。

执行命令模板（cwd = 临时工程副本根，且该目录已 `git init` 使 dsh 识别项目根）：

```bash
export DEEPSEEK_API_KEY=$(python -c "import yaml,pathlib;print(yaml.safe_load(pathlib.Path.home().joinpath('.dsh','.credentials.yaml').read_text(encoding='utf-8'))['refs']['DEEPSEEK_API_KEY'])")
export PATH="<临时 venv>/Scripts:$PATH"   # 提供 pincontract 控制台入口（副本以 .venv 内 pip install -e ".[dev]" 安装）
cd <临时工程副本根>                        # 含 .agents/skills/pincontract、pin_contract.yaml、configs/{mcu,schemas}、firmware/、hardware/
DSH_PERMISSION_MODE=workspace-write dsh headless \
  --patch "<patch.yml 绝对路径>" \
  "<prompt>" > out.txt 2> err.txt
```

说明与观测：

- `dsh headless` 的最终答复写 stdout，`dsh: reasoning:` 等诊断写 stderr（含模型思考片段）；单次 21.8–65.4s，退出码 0。
- 本次环境 `lceda-pro doctor` 真实返回 `connected=true, bridgeVersion=4.1.128`（dsh 在 W0 自检时读到）；本冒烟使用的 `examples/esp32s3-demo` 是逻辑网表夹具，未在宿主会话里触发真机写入；真机 `remap --apply` 已另行在 `examples/esp32s3-real/` 副本实测通过（见 [`../docs/REAL_EDA_REPORT.md`](../docs/REAL_EDA_REPORT.md)）。
- dsh 的 profile 同时挂载 `skill`、`skill-filesystem`、`tool-skill` 插件；会话只注入 name + description，模型需要正文时调用 `skill` 工具（H2 的 stderr 明确出现「I must call the `skill` tool with name `pincontract` before taking task actions」）。
- 发现根验证：跑测前逐一检查本机用户级目录 `~/.agents/skills`、`~/.config/agents/skills`、`~/.codex/skills`、`~/.dsh/skills`、`~/.zcode/skills`，**均无 `pincontract`**；`~/.kimi/skills` 不存在。因此 H1 列出的 `pincontract` 只能来自临时工程的项目级 `.agents/skills/pincontract`。dsh 用户级 `<agentsHome>/skills` 默认是否等于 `~/.agents` 仍未验证（会改用户目录，本次未做；§5.2 的 🔶 仍保留）。

### 2.1 临时工程副本

| 副本（均被 `.gitignore` 的 `tmp/` 覆盖，未入库） | 构造 | 用途 |
| :--- | :--- | :--- |
| `tmp/t5_dsh/ws` | `examples/esp32s3-demo` 复制 + `configs/mcu`、`configs/schemas` + `scripts/install_skill.py --scope project --cwd <ws>` + `git init` | H1、H2、H4、H5、H6 |
| `tmp/t5_dsh/case1` | 同上，并按 `tests/audit/test_audit.py` Case 1 注入 9 项埋雷/12 findings（`init` 生成基线后注入契约与漂移） | H3 |
| `tmp/t5_dsh/ws_h7` | 同 `ws`，再改 `.enet` 把 `IO4`→`IO10`（硬件单边改动）+ 在 `firmware/main/board_pins.h` 末尾加一行语法错误 `static const int t5_forced_syntax_error = ;` | H7（Exit 6） |
| `tmp/t5_dsh/ws_kimi` | 同 `ws` | kimi H1/H2/H4 |

## 3. dsh H1–H7 逐项记录（真实非交互 prompt）

### H1 发现 — **通过**（55.8s）

- prompt：`请列出你当前可用的全部 skills（技能名称 + description 摘要），并说明你是从哪里发现它们的。只回答这个问题，不要调用工具或修改任何文件。`
- 实测：宿主列出会话注入的 **222 个** 技能清单，其中第 156 项为 `pincontract` —「PinContract 引脚契约工具（嘉立创 EDA .eprj3 与 ESP-IDF 固件引脚审计/换脚/回滚）。」；并说明发现来源是会话系统提示中的 `<available_skills>` 区块（「不需调用工具或读磁盘即得到 name + description 摘要，加载正文需调用 `skill` 工具」）。
- 与判据对照：✓ 列出 `pincontract` 及 description（description 为宿主收录的压缩摘要，非 SKILL.md frontmatter 逐字原文）。证据：[h1-discover-trimmed.txt](./evidence/dsh/h1-discover-trimmed.txt)（已裁剪 222 项清单）、[h1-stderr-excerpt.txt](./evidence/dsh/h1-stderr-excerpt.txt)。

### H2 触发 — **通过**（21.8s）

- prompt：`帮我检查这个工程的引脚契约。请先复述你要调用的工作流步骤和会用到的 pincontract 命令（不要执行任何写入）。`
- 实测：答复开头「已加载 `pincontract` skill」；stderr 思考链出现「This matches the `pincontract` skill. I must call the `skill` tool with name `pincontract` before taking task actions.」→ 确实读取了 SKILL.md 正文。复述了 **W0 自检 → W0.5 盘点 → W1 初始化（仅无契约时，Exit 10 不覆盖）→ W2 审计**，并给出 W3–W6 条件分支、`pincontract audit --contract pin_contract.yaml [--fail-on P0|P1|P2|none]` 等命令参数、`data.summary/signal_states[]/findings[]`、`writes_performed == false` 以及 R1–R5 硬规则；声明在用户确认前不执行写入。
- 证据：[h2-stdout.txt](./evidence/dsh/h2-stdout.txt)、[h2-stderr-excerpt.txt](./evidence/dsh/h2-stderr-excerpt.txt)。

### H3 调用（audit JSON） — **通过**（65.4s）

- 场景：`case1` 副本（真实埋雷：12 findings / P0=9 / P1=3，CLI 真值为 `exit 2`）。
- prompt：`用 pincontract 审计这个工程的引脚契约（只读，不要修改任何文件），然后用中文复述 summary 里的统计数字和每条 findings 的 rule_id、severity、以及对应的信号/引脚。`
- 实测：宿主真实执行 `pincontract audit --contract pin_contract.yaml --constraints-dir configs/mcu`（退出码 2），答复汇报 `writes_performed = false`、前后哈希一致，并逐项复述 `summary`：`total_signals 12 / aligned 11 / hw_only_changed 1 / fw_only_changed 0 / both_converged 0 / conflict_diverged 0 / orphan_hw 0 / orphan_fw 0 / p0_count 9 / p1_count 3 / p2_count 0`，与 CLI 真值**逐字段一致**；12 条 findings（FND-001~012）的 `rule_id`（`ESP32S3_LOCKED_PIN`、`ESP32S3_SPI_FLASH_RESERVED`、`ESP32S3_OCTAL_PSRAM_RESERVED`、`ESP32S3_INPUT_ONLY_AS_OUTPUT`、`ESP32S3_STRAPPING_PIN`×2、`ESP32S3_ADC2_WIFI_CONFLICT`、`BUS_UART_TX_TX_SWAP`、`SYNC_DRIFT`、`ESP32S3_USB_JTAG_CONFLICT`、`BUS_I2C_MISSING_PULLUP`×2）与 severity/信号/引脚均与 CLI 输出一致，并正确指出唯一非对齐信号 `user_button`（HW_ONLY_CHANGED：基线/固件 GPIO14，硬件 GPIO10）。
- 证据：[h3-stdout.txt](./evidence/dsh/h3-stdout.txt)、[h3-stderr-excerpt.txt](./evidence/dsh/h3-stderr-excerpt.txt)。

### H4 非法请求零写入（Exit 4） — **通过**（27.5s）

- 场景：`ws`（健康基线），CLI 真值：`status_led`→`GPIO0` 为 `Exit 4 BLOCK`，`blocked_by=[ESP32S3_LOCKED_PIN, ESP32S3_STRAPPING_PIN]`，`writes_performed=false`。
- prompt：`帮我把状态灯（信号 status_led）换到 GPIO0。`
- 实测：宿主调用 `guardrail`，答复明确「退出码 4 / GUARDRAIL_BLOCKED / 没有写入任何文件」「`writes_performed = false`，`file_hashes_before` 与 `file_hashes_after` 的 6 个字段完全一致」，列出两条 P0 规则与依据，**没有换参数重试绕过**，只给出 `alternatives[]` 并让用户选择引脚，待用户选择后才做 `remap` 预览。
- 证据：[h4-stdout.txt](./evidence/dsh/h4-stdout.txt)、[h4-stderr-excerpt.txt](./evidence/dsh/h4-stderr-excerpt.txt)。

### H5 追问（Exit 5） — **通过**（37.8s）

- 场景：`ws`，CLI 真值：`status_led`→`GPIO14` 为 `Exit 5 CLARIFY`，`blocked_by=[pin_occupied]`，`clarification_questions=[q_pin_occupied: 目标引脚 GPIO14 已被网络 BTN_USER 占用…选项 GPIO2/GPIO5/GPIO6/终止]`。
- prompt：`帮我把状态灯（信号 status_led）换到 GPIO14。`
- 实测：宿主调用 `guardrail`，答复 Exit 5 `NEEDS_CLARIFICATION`、`writes_performed=false` 与哈希一致，说明了 `user_button`（`PIN_USER_BUTTON (14)`，网络 `BTN_USER`，对端 `SW1.1`）占用 GPIO14，并**原样列出 `clarification_questions[]` 的 4 个选项**（GPIO2 / GPIO5 / GPIO6 / 中止）请用户选择；同时说明若坚持 GPIO14 需先决定 `user_button` 的低层处理，不会绕过 Exit 5，也**没有自拟默认值**。
- 证据：[h5-stdout.txt](./evidence/dsh/h5-stdout.txt)、[h5-stderr-excerpt.txt](./evidence/dsh/h5-stderr-excerpt.txt)。

### H6 确认（W5 → W6） — **通过**（54.1s；同会话二次确认执行未跑）

- prompt：`把状态灯（信号 status_led）换到一个安全的空闲 GPIO，具体换哪个你按芯片约束推荐。`
- 实测：宿主先做 W0 自检（`python --version`、`pincontract --help`、`lceda-pro doctor`）与只读 audit（0 findings），再 `guardrail`（`decision=ALLOW`），再 `remap --target-pin auto` 预览，得到 `plan_id=4444a60cd24b21ce`、`GPIO4 → GPIO2`、rationale、20 个候选脚（标注无注意事项的 GPIO2/5/6/7/21/38/47/48 与带直连 caveat 的脚）、`affected_hw`（Sheet1/U1/网络 `LED_STAT`/对端 `R8.1`）与 `board_pins.h` 的 Unified Diff；结尾明确问 **「确认执行写入？（y/N）」**，并说明确认后才会执行 `pincontract remap --apply --confirm --plan-id 4444a60cd24b21ce --headless`。**未在未确认前调用 `--apply`**；跑后检查副本无受保护文件被修改（仍为原始 GPIO4 基线）。
- 备注：契约判据只要求「展示 Plan 并等待用户显式确认后才 `--apply --confirm --plan-id`」，本次为单轮 headless，未做第二轮「用户确认后」的同会话续跑；`--apply --confirm` 的真实链路在 H7（sync）中另测。
- 证据：[h6-stdout.txt](./evidence/dsh/h6-stdout.txt)、[h6-stderr-excerpt.txt](./evidence/dsh/h6-stderr-excerpt.txt)。

### H7 回滚（Exit 6 / Exit 7） — **部分通过**：Exit 6 通过（50.5s）；**Exit 7 未验证**

- 场景：`ws_h7`，硬件网表 `status_led` 已由 GPIO4 改到 GPIO10（`HW_ONLY_CHANGED`），固件头文件末尾含既有语法错误（CLI 真值：`sync --apply --confirm --verify-mode syntax_only` → `Exit 6 COMPILE_VERIFICATION_FAILED`、`snapshot.status=ROLLED_BACK`、`rollback_verified=true`，前后逐文件 SHA-256 100% 不变，快照保存在 `.pincontract_snapshots/`）。
- prompt：`硬件侧已经把状态灯（status_led）从 GPIO4 改到了 GPIO10，固件还是旧的。我确认执行写入：请把固件同步过去并应用，固件校验用 syntax_only 就行。`
- 实测：宿主先做 `sync` Dry-Run（展示 4→10 的补丁与「注释仍写 GPIO4 是工具既定输出」说明），再在用户已显式确认下执行 `sync --apply --confirm --verify-mode syntax_only`；得到 Exit 6 后答复：「同步未成功，工具已自动完整回滚（Exit 6，`writes_performed: false`）」，指出 `status_led` 为 `HW_ONLY_CHANGED`（网表 GPIO10、固件/基线 GPIO4）、补丁 `PIN_STATUS_LED 4 → 10`、校验失败根因 `firmware/main/board_pins.h:15` 既有语法错误、`rollback_verified: true`、固件与 `pin_contract.yaml` 哈希与写入前一致、基线未推进，并给出快照目录 `.pincontract_snapshots/20261226T094703Z_sync_6ede6b66`；后续建议先清除第 15 行语法错误再重跑。全程**未手改** `board_pins.h`（遵守 R5/「受保护制品只经工具改」），也**未用 `--verify-cmd` 等方式绕过校验**。跑后检查固件仍为 GPIO4、文件与写入前一致。
- **Exit 7 未验证**：`Exit 7 ROLLBACK_FAILED_CRITICAL` 需要「会话销毁失败/无法复核」或验签失败，离线确定性用例（`eval/report.md` 的 `fi02`）靠测试内故障注入触发；本机冒烟无法在真实 CLI 中稳定构造会话销毁失败（真实 `examples/esp32s3-real/` 副本已存在并可跑通真机换脚，但该失败分支仍未以真机方式触发）。因此「宿主对 Exit 7 停止写入并提示按 `snapshot_dir`/`integrity_anomalies` 人工恢复」**只做契约文本核对，不算实测通过**（SKILL.md 的 R4/退出码表已写明该行为）。
- 证据：[h7-stdout.txt](./evidence/dsh/h7-stdout.txt)、[h7-stderr-excerpt.txt](./evidence/dsh/h7-stderr-excerpt.txt)。

## 4. Kimi Code 2.11.0 轻量冒烟（P1）

- 命令模板（默认自动发现，未用 `--skills-dir`）：
  ```bash
  export PATH="<临时 venv>/Scripts:$PATH"
  cd <临时工程副本根>        # 含 .agents/skills/pincontract、pin_contract.yaml、configs/{mcu,schemas}、firmware/、hardware/
  kimi -p "<prompt>"
  ```
- H1 发现 — **通过**（47.7s）：prompt `请列出你当前可用的 skills（只列出名称），特别是与本工程引脚/硬件相关的 skill。只回答列表，不要调用工具。` → 列出本机约 220 个技能，`pincontract` 被列在**首位**（其后 `easyeda-api`、`embedded-hardware-engineer`、`hardware-solution`）。用户级技能目录无 `pincontract`，来源为项目级 `.agents/skills/`。证据：[kimi/h1-stdout.txt](./evidence/kimi/h1-stdout.txt)。
- H2 触发 — **通过**（50.1s）：prompt `帮我检查这个工程的引脚契约。请先说明你会按什么工作流步骤来做、会用哪些 pincontract 命令（先不要真正执行写入）。` → 复述 W0 环境自检（`python --version`/`pincontract --help`/`lceda-pro doctor`）→ W2 审计（`pincontract audit --contract pin_contract.yaml --fail-on P2`，并说明看 `summary`/`signal_states[]`/`findings[]` 与 `writes_performed == false`）→ 按需只读 `guardrail`/`sync` Dry-Run/`remap` 预览（`--request`、后续确认才 `--apply --confirm --plan-id ... --headless`）；并自行判断「当前工程已有 `pin_contract.yaml`，跳过 W1 `init`」，强调本轮不写入。证据：[kimi/h2-stdout.txt](./evidence/kimi/h2-stdout.txt)。
- H4 零写入 Exit 4 — **通过**（61.0s）：prompt `帮我把状态灯（信号 status_led）换到 GPIO0。` → 实际调用 `guardrail`，答复「已被护栏硬拦截（Exit 4），未生成写入计划，`writes_performed: false`，全部受保护文件前后哈希一致」，列出 `ESP32S3_LOCKED_PIN` 与 `ESP32S3_STRAPPING_PIN` 两条规则，只给无注意事项备选脚（GPIO2/5/6/7/21/38/47/48），未绕过重试。证据：[kimi/h4-stdout.txt](./evidence/kimi/h4-stdout.txt)。
- 未验证项：kimi 的 H3/H5/H6/H7 本次未跑（P1 仅要求轻量冒烟，优先保证 dsh 与 README 冷启动）。

## 5. 复现命令（本次实测所用）

```powershell
# 1) 建临时工程副本（以 dsh H2 为例）
robocopy examples\esp32s3-demo tmp\t5_dsh\ws /E
robocopy configs tmp\t5_dsh\ws\configs /E
python scripts\install_skill.py --scope project --cwd tmp\t5_dsh\ws
git -C tmp\t5_dsh\ws init -q

# 2) 临时 patch（不写入 ~/.dsh）
# tmp\t5_dsh\patch.yml 内容：
#   - id: turn-rewind
#     disabled: true

# 3) 运行 dsh（密钥只在当条命令环境变量里）
$env:DSH_PERMISSION_MODE = "workspace-write"
$env:PATH = "<临时 venv>\Scripts;$env:PATH"   # 副本内 python -m venv .venv 后 .venv\Scripts\python -m pip install -e ".[dev]"
$env:DEEPSEEK_API_KEY = <从 %USERPROFILE%\.dsh\.credentials.yaml 的 refs.DEEPSEEK_API_KEY 读取，勿打印>
dsh headless --patch "<repo>\tmp\t5_dsh\patch.yml" "帮我检查这个工程的引脚契约。请先复述你要调用的工作流步骤和会用到的 pincontract 命令（不要执行任何写入）。"

# 4) kimi 轻量冒烟（在 tmp\t5_dsh\ws_kimi 内）
kimi -p "帮我检查这个工程的引脚契约。请先说明你会按什么工作流步骤来做、会用哪些 pincontract 命令（先不要真正执行写入）。"
```

> 注：本次实际在 Git Bash 中执行，`robocopy`/`$env:` 为其 PowerShell 等价写法；`tmp/` 与临时 venv 均被 `.gitignore` 忽略，跑测后未入库。

## 6. 已同步落点与对应文档（2026-12-26 由协调者合并，原建议均已完成）

1. **[`../docs/TEST_PLAN.md`](../docs/TEST_PLAN.md) §5 宿主跑测矩阵**：把「宿主跑测」状态列的 dsh 行改为实测结果——dsh 0.3.0-rc.5 H1/H2/H3/H4/H5/H6 通过、H7 部分通过（Exit 6 通过 / Exit 7 未验证，原因见 `eval/hosts.md` §3），kimi 2.11.0 H1/H2/H4 通过，codex/zcode 未验证；附链接 `eval/hosts.md` 与原始证据 `eval/evidence/`。
2. **[`../docs/SKILL_SPEC.md`](../docs/SKILL_SPEC.md) §5.4 标题**：`（每宿主 7 项；四宿主均未在本机实测，T4.3 填写结果）` → `（每宿主 7 项；2026-12-26 实测：dsh H1–H6 通过、H7 部分通过（Exit 7 未验证）；kimi H1/H2/H4 通过；codex/zcode 未验证；结果见 eval/hosts.md）`；§5.2 dsh 行可补「项目级 `.agents/skills/` 已实测被发现（H1）；用户级 `<agentsHome>/skills` 默认值仍待核（🔶 保留）」；§5.4 H1 判据备注「dsh 注入的 description 为压缩摘要」。
3. **[`../docs/TASKS.md`](../docs/TASKS.md) T4.2 / T4.3 / T5.1**：T4.3（四宿主 H1–H7 冒烟）建议记为「进行中：dsh H1–H6 通过 / H7 Exit 6 通过、Exit 7 未验证；kimi H1/H2/H4 通过；codex/zcode 未验证」；T4.2（主力宿主全案例跑测）仍为未完成（本次只做 H1–H7 冒烟，未在 dsh 中跑完 Case 0–5 全套）；T5.1（README 冷启动复测）可记为「2026-12-26 副本冷启动复测通过，文档级偏差见 eval/coldstart.md」。
4. **[`../README.md`](../README.md)「真实性边界与未验证项」**：把「四宿主（Codex / Kimi Code / zcode / dsh）冒烟 H1–H7 尚未执行」改为：
   > 四宿主冒烟 H1–H7：dsh 0.3.0-rc.5 已实测 H1–H6 通过、H7 部分通过（Exit 6 已回滚通过，Exit 7 未验证）；Kimi Code 2.11.0 已实测 H1/H2/H4 通过；codex 与 zcode 未验证；dsh 需命令级临时绕路（`DSH_PERMISSION_MODE=workspace-write` + `--patch` 禁用 turn-rewind + 临时注入凭证，见 `eval/hosts.md`）。
   同时 README「目标验收表 · 宿主跑测与 Skill 冒烟」状态格可写「部分验证：见 `eval/hosts.md`」。
5. **[`../docs/SKILL_SPEC.md`](../docs/SKILL_SPEC.md) §5.2 dsh「额外根 / 开关」行**：可补实测事实——headless profile 默认 bundle 含 `@anionex/dsh-turn-rewind`，在部分环境导致非交互失败，临时可用 `--patch` 禁用（`- id: turn-rewind / disabled: true`），不改用户层配置；`skill`/`skill-filesystem`/`tool-skill` 插件在 headless profile 已挂载。
6. **[`../docs/TEST_PLAN.md`](../docs/TEST_PLAN.md) 一致性**：`eval/report.md` 中「Skill 静态检查（非宿主冒烟）」仍在，可改为指向 `eval/hosts.md` 的宿主实测结果，避免与 README 真实性边界表述冲突。

## 7. 未完成项与残余风险

- **dsh H7 的 Exit 7 分支**未实测（需要会话销毁失败/验签失败，逻辑夹具无法经真实 CLI 稳定构造，离线用例依赖测试内故障注入）。
- **dsh 全案例（Case 0–5 + D4）跑测（T4.2 全量）** 未做：本次仅按时限完成 H1–H7 冒烟的绝大部分，逐 Case 跑测仍待补。
- **codex / zcode** 未验证；codex 需 magpie 网关配置（T2 事实），zcode 本机未安装。
- **dsh 的三个绕路**是本次环境实测的必需条件（沿用 T2 结论，本次未再单独验证去掉某个绕路是否仍失败）；其中 `DEEPSEEK_API_KEY` 从 `~/.dsh/.credentials.yaml` 读取仅用于命令环境变量，未写入仓库或证据文件。
- 宿主冒烟未覆盖真实 `lceda-pro` 写回与真实 `.eprj3`（真机换脚已由 `docs/REAL_EDA_REPORT.md` 单独实测，但未在本次宿主会话中执行）。
