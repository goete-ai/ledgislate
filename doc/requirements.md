# Requirements and implementation ownership

This crosswalk describes the full requested product. Every production owner is pending in this scaffold. Reference cases and plan validation do not establish implemented behavior.

| ID | Required capability | Implementation owners | Planned verification |
|---|---|---|---|
| R01 | Readable catalogue and native implementation tracker | 01.01, 01.05 | Lossless parser and native tracker checks |
| R02 | Local workspace state and evidence outside Git | 02.02, 03.02 | No evidence Git commits/refs and external root checks |
| R03 | Stable qualification cases and candidate revisions | 05.01, 03.06 | Multiple immutable candidate histories |
| R04 | Exact effective staged/commit inputs | 03.03, 12.01 | Partial staging and actual commit mode matrix |
| R05 | Branch and destination-bound merge qualification | 13.01, 13.02 | Source/destination movement and integration tree tests |
| R06 | Generic non-Git action flow | 11.05 | Local artifact publication verifier |
| R07 | Message, file and directory evidence | 04.01, 04.02 | Owned byte capture and full directory manifests |
| R08 | Imported versus observed provenance | 04.05, 10.05 | Forged provenance and stale report negative controls |
| R09 | Immutable attempts/results and explicit current selections | 05.02, 05.03 | Out-of-order results and no historical-pass laundering |
| R10 | Targeted, subset and all-instance reset | 07.01, 07.02, 08.03 | Some/all/pending reset and exact retries |
| R11 | Pre-reset late runs/imports cannot clear new epochs | 07.02, 07.04 | Barrier-controlled run/reset/finish and batch laundering |
| R12 | Integration-only edit preserves independent unit clearance | 06.03, 06.05 | I02 real Git and workspace counterparts |
| R13 | Shared files, new paths and non-content changes invalidate | 06.02, 06.04 | Add/delete/rename/mode/type/symlink/lockfile matrix |
| R14 | Unknown coverage and incomplete inputs fail conservatively | 06.04 | Unknown new config and incomplete inventory |
| R15 | Separate readiness/order/result dependencies | 01.03, 05.05, 07.03 | Mixed-edge diamonds and independent resets |
| R16 | Policy revisions and explicit changed obligations | 01.04, 07.05 | No silent scope narrowing or stale policy reuse |
| R17 | Waivers and not-applicable distinct from passes | 05.04 | Epoch/expiry/predicate disposition matrix |
| R18 | Public temporary-script Python API | 09.01, 09.05 | Installed scripts without private imports |
| R19 | Language-neutral whole-request bulk protocol | 09.02, 09.03, 09.04 | Invalid final operation and concurrent exact retries |
| R20 | Read-only explanations, previews and live invalidation | 06.06, 08.04, 18.04 | No watcher/hook required and no-write sentinels |
| R21 | Optional captured executions and complete test reports | 10.01, 10.04 | Real processes plus missing/zero/skipped case refusal |
| R22 | Prepare, observe and finalize an action once | 11.02, 11.03, 12.02 | Verified outcome vectors and duplicate observations |
| R23 | Recover Git success with pending ledger accounting | 11.04, 12.05 | Crash-after-commit and reset-order ambiguity |
| R24 | Optional pre/post/ref hook integration | 14.01, 14.02, 14.03, 14.04, 14.05 | Owned installation and actual hook coverage |
| R25 | Amend, ff, squash and conflict-specific outcomes | 12.04, 13.03, 13.04 | Real mode-specific action receipts |
| R26 | Follow explicit rebase and rewrite lineage | 15.01, 15.02, 15.03, 15.04 | Native maps plus split/drop and missing objects |
| R27 | Multiple configurable evidence compaction stages | 16.01, 16.03, 16.04 | Clock-driven lossless then lossy transitions |
| R28 | Deletion, pins and shared-reference safety | 16.02, 16.05, 16.06 | GC/new-pin/action races and payload canary scan |
| R29 | Durable logical publication and exact idempotency | 02.03, 02.04 | Every root/object publication failpoint |
| R30 | Coherent reads and explicit migrations/rebuild | 02.05, 02.06, 17.02 | Reader/writer barriers and upgrade kills |
| R31 | Backup, export, import and integrity | 17.01, 17.03, 17.04 | Reachable-generation round trips and corruption |
| R32 | No hidden code execution, network or privilege claims | 18.01, 18.04 | Positive-controlled import/network/write sentinels |
| R33 | Correctness-preserving scale, no silent semantic caps | 06.07, 18.02 | Full-oracle parity and structural work counts |
| R34 | Machine errors, safe text and shell conveniences | 08.05, 08.06 | All command envelope/pipe/editor tests |
| R35 | Real end-to-end, platform and exact-artifact acceptance | 19.01, 19.02, 19.03, 19.04, 19.05, 20.01, 20.02, 20.03, 20.04 | Complete discovery, installed modes and final extraction |
| R36 | History survives reset, policy edits, rewrite and retention | 05.06, 15.04, 16.05 | Original immutable receipts with later annotations |

The machine-readable source is [requirements.json](../spec/requirements.json). Detailed acceptance criteria and real dependency/sequence edges are in [TASKS.md](../TASKS.md). See [testing](testing.md) and [implementation strategy](implementation-strategy.md) for acceptance boundaries.
