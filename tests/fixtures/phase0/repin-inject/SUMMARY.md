# Phase 0 re-pin spike — PASS (injected failure rolled back to the pristine baseline)

**Aborted:** `InjectedFailure: INJECTED FAILURE: aborting after the schematic write, before the PCB update (rollback must restore the baseline)`

- signal **CHG_LED_A**: pin `R4-2` -> pin `U1-5` (donor net `PROG`, survivor `R3-1`)
- run dir: `<repo>\tmp\runs\20261208T093003Z-repin-full-inject`
- inject-failure: `True`

## File hashes (before only — the run aborted before the after-hash stage)

| file | before |
|---|---|
| `LiIon-555-Breathing-Light.eprj3` | `fc28328c671eb5b6` |
| `pcb/PCB2.epcb2` | `79078318e4892a6b` |
| `sch/Schematic1/P1.esch2` | `1d6672ea7481f6a9` |
| `sch/Schematic1/Schematic1.ecfg` | `f7e9fe90f9ca42e5` |

Restored state vs pristine baseline: `{"changed": [], "missing": [], "added": []}` — the working copy is byte-identical to the baseline again.

## Headless sessions (closed and verified with `session list`)

| phase | sessionId | close status | `session list` verified | via abort |
|---|---|---|---|---|
| `baseline` | `ba93bd77-f35f-45a0-b22b-08007d297206` | `closed` | **True** | False |
| `abort` | `ae18ce38-ecb5-48d1-a742-a6757ebcc50a` | `closed` | **True** | False |
| `after-injected-rollback` | `0bfdf596-601a-425e-96bd-7a9c8acdf32d` | `closed` | **True** | False |

## Atomic rollback after the injected failure

- files restored from stash; hash diff vs pristine baseline: `{"changed": [], "missing": [], "added": []}`
- rollback clean: **True**
- reopen after rollback: netlist identical = **True**, pads identical = **True**
- after rollback: ERC warnings = 1, DRC violations = 0, ratlines = 0

## Reference sample `<sample>`

- pristine at start: **True**
- pristine at end: **True**
- changed files: `none`
