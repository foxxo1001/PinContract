# Phase 0 re-pin spike — PASS (injected failure rolled back to the pristine baseline)

**Aborted:** `RuntimeError: INJECTED FAILURE: aborting after the schematic write, before the PCB update (rollback must restore the baseline)`

- signal **CHG_LED_A**: pin `R4-2` -> pin `U1-5` (donor net `PROG`, survivor `R3-1`)
- run dir: `<repo>\tmp\runs\20261207T063942Z-repin-full-inject`
- inject-failure: `True`

## File hashes (before only — the run aborted before the after-hash stage)

| file | before |
|---|---|
| `LiIon-555-Breathing-Light.eprj3` | `fc28328c671eb5b6` |
| `pcb/PCB2.epcb2` | `79078318e4892a6b` |
| `sch/Schematic1/P1.esch2` | `1d6672ea7481f6a9` |
| `sch/Schematic1/Schematic1.ecfg` | `f7e9fe90f9ca42e5` |

Restored state vs pristine baseline: `{"changed": [], "missing": [], "added": []}` — the working copy is byte-identical to the baseline again.

## Atomic rollback after the injected failure

- files restored from stash; hash diff vs pristine baseline: `{"changed": [], "missing": [], "added": []}`
- rollback clean: **True**
- reopen after rollback: netlist identical = **True**, pads identical = **True**
- after rollback: ERC warnings = 1, DRC violations = 0, ratlines = 0

## Reference sample `<sample>`

- pristine at start: **True**
- pristine at end: **True**
- changed files: `none`
