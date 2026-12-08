# Phase 0 re-pin spike — PASS

- signal **CHG_LED_A**: pin `R4-2` -> pin `U1-5` (donor net `PROG`, survivor `R3-1`)
- run dir: `<repo>\tmp\runs\20261208T092808Z-repin-full`
- inject-failure: `False`

## Acceptance criteria (this is what `ok` means)

| criterion | result |
|---|---|
| `oldPinDetached` | **PASS** |
| `newPinJoined` | **PASS** |
| `otherEndpointsUnchanged` | **PASS** |
| `unrelatedPadsUnchanged` | **PASS** |
| `unrelatedLinesUnchanged` | **PASS** |
| `expectedRatlineMarked` | **PASS** |
| `importChangesTrue` | **PASS** |
| `pcbSaveTrue` | **PASS** |
| `expectedProjectFilesChanged` | **PASS** |
| `padIndexComplete` | **PASS** |
| `rollbackClean` | **PASS** |
| `originalPristine` | **PASS** |

## The four PCB judgments

| question | result | evidence |
|---|---|---|
| old pin `R4-2` left CHG_LED_A? | YES | pad net `CHG_LED_A` -> `(empty)` |
| new pin `U1-5` joined CHG_LED_A? | YES | pad net `PROG` -> `CHG_LED_A` |
| unrelated pads untouched? | YES | 102 physical pads indexed (99 pad names); changed pads (excluding the two re-pinned ones): none |
| unrelated tracks untouched? | YES | 457 -> 457 PCB tracks compared by net/layer/endpoints; differences: none |
| expected ratline marked unrouted? | YES | 1 ratline(s) on net CHG_LED_A: [{"primitiveId": "rat96a26fc27b9952abe8d8a725ac66abdc54", "net": "CHG_LED_A", "startId": "96a26fc27b9952abe8", "endId": "d8a725ac66abdc54", "start": {"x": 482.2849999999999, "y": 584.7901}, "end": {"x": 541.5, "y": 338.6}, "length": 253.21133774578502, "locked": false}] |

- DRC violations 0 -> 5; PCB nets 21 -> 21
- donor survivor `R3-1`: PROG -> PROG
- signal other end `D2-1`: CHG_LED_A -> CHG_LED_A

### DRC attribution after the re-pin (primitive ids resolved)

| rule | type | object 1 | object 2 | position |
|---|---|---|---|---|
| `copperThickness1oz` | `Safe Spacing` | track net `CHG_LED_A` | pad `R4-2` net `(empty)` (before `CHG_LED_A`) | {"x": 541.5, "y": 338.6} |
| `copperThickness1oz` | `Safe Spacing` | track net `PROG` | pad `U1-5` net `CHG_LED_A` (before `PROG`) | {"x": 482.30000000000007, "y": 584.8} |
| `copperThickness1oz` | `Safe Spacing` | track net `PROG` | pad `U1-5` net `CHG_LED_A` (before `PROG`) | {"x": 481, "y": 586.6} |
| `Common` | `No Connection` | pad `U1-5` net `CHG_LED_A` (before `PROG`) | — | {"x": 482.2849999999999, "y": 584.7901} |
| `Common` | `No Connection` | track net `CHG_LED_A` | — | {"x": 585.25, "y": 338.6} |

## File hashes (before / after / rollback)

| file | before | after | changed |
|---|---|---|---|
| `LiIon-555-Breathing-Light.eprj3` | `fc28328c671eb5b6` | `16a623e0a2927a52` | yes |
| `pcb/PCB2.epcb2` | `79078318e4892a6b` | `0a24eb9eeb77f272` | yes |
| `sch/Schematic1/P1.esch2` | `1d6672ea7481f6a9` | `fc9df84e6fb5d74c` | yes |
| `sch/Schematic1/Schematic1.ecfg` | `f7e9fe90f9ca42e5` | `f7e9fe90f9ca42e5` | no |

## Rollback

- files restored, hash diff vs pristine baseline: `{"changed": [], "missing": [], "added": []}`
- rollback ok: **True**

- reopen after rollback: schematic netlist identical = **True**, PCB pad nets identical = **True** (netlist sha256 `b9d5fb2ec6c2e284`)

## Headless sessions (closed and verified with `session list`)

| phase | sessionId | close status | `session list` verified | via abort |
|---|---|---|---|---|
| `baseline` | `3e1c4374-04de-4cd7-a749-c69a24032e27` | `closed` | **True** | False |
| `repin` | `3caa08a8-7164-4c82-ac07-a97d4883dc28` | `closed` | **True** | False |
| `reopened` | `1a7b247b-94d5-4cac-a728-f8d114b67ad7` | `closed` | **True** | False |
| `after-rollback` | `9cd82405-e953-4ce2-a427-3a6f2925986b` | `closed` | **True** | False |

## Reference sample `<sample>`

- pristine at start: **True**
- pristine at end: **True**
- changed files: `none`

## Non-interactive PCB update calls

- `pcb_Document.importChanges(undefined, true)` -> `True`
- `pcb_Document.save()` -> `True`
- ratline settle: `settledBy=ratlines-unchanged`, `timedOut=False`, `polls=3`, `waitedMs=1382` (status still `active` — the build keeps reporting `active` after the list is complete, so the wait exits on an unchanged list)
- pad net diff: `{"R4-2@541.5,338.6": ["CHG_LED_A", ""], "U1-5@482.3,584.8": ["PROG", "CHG_LED_A"]}`

### DRC right after the PCB update

5 violation(s), state `failed`:

| rule | type | obj1 | obj2 | position |
|---|---|---|---|---|
| `copperThickness1oz` | `Safe Spacing` | `d8a725ac66abdc54` (Track) | `5aa164f67bec9af6e7` (SMD Pad) | {"x": 541.5, "y": 338.6} |
| `copperThickness1oz` | `Safe Spacing` | `0268bc597f21852c` (Track) | `96a26fc27b9952abe8` (SMD Pad) | {"x": 482.30000000000007, "y": 584.8} |
| `copperThickness1oz` | `Safe Spacing` | `12e4acb73f2bad67` (Track) | `96a26fc27b9952abe8` (SMD Pad) | {"x": 481, "y": 586.6} |
| `Common` | `No Connection` | `96a26fc27b9952abe8` (SMD Pad) | `None` (None) | {"x": 482.2849999999999, "y": 584.7901} |
| `Common` | `No Connection` | `d8a725ac66abdc54` (Track) | `None` (None) | {"x": 585.25, "y": 338.6} |

### ERC after the re-pin (schematic warnings)

- `warn` / `SHOWDANDLING`: `$1N244`
- `warn` / `ATTRMATCHCODE`: `Q1($1I8)`
- `warn` / `CHECKFLOATPIN`: `R4` (`2`)
