# UAD-E11-WP23 to WP29 — Release Gate Record (F0 Offline Contract Pass)

- **Work packages:** [#826](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/826) (WP23 Windows native), [#827](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/827) (WP24 Linux native), [#828](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/828) (WP25 macOS native), [#829](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/829) (WP26 virtual machine), [#830](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/830) (WP27 container), [#831](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/831) (WP28 hypervisor), [#832](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/832) (WP29 cloud infrastructure)
- **Parent epic:** [UAD-E11 (#13)](https://github.com/Pick-Your-AI/universal-asset-discovery/issues/13)
- **Tier definitions:** [`docs/quality/define-fixture-grades-verify-acc.md`](../quality/define-fixture-grades-verify-acc.md) section 2
- **Gate matrix:** same file, section 3 (`PLAT-*` rows)

## 1. Purpose

Each of these work packages has the acceptance criterion "The linked execution issue records evidence for the applicable release gate". This record states which release gate applies, what offline `F0` evidence is on file now, and why the work packages and platform gates stay open until `F2`/`F3` verification is recorded.

## 2. Decision

1. **F0 is an offline contract pass only:** Tier `F0` (`F0-synthetic-offline`, `evidence_grade: "offline-synthetic"`, `actual_environment: "offline"`) is recorded as an offline contract pass on file. It supports only the claims that the tier table allows: schema validity, normalization, confidence math, and refusal logic. It does not verify a platform, does not complete `UAD-E11-WP23` through `UAD-E11-WP29`, and does not meet any `PLAT-*` gate.
2. **Applicable release gates:** The applicable release gate for each platform is the `PLAT-*` row of the gate matrix in `docs/quality/define-fixture-grades-verify-acc.md` section 3 and `docs/quality/strategy.md` section 4 (listed per work package in section 3 below). This record does not change either file.
3. **Work packages stay open:** `UAD-E11-WP23` through `UAD-E11-WP29` remain open where their acceptance criteria call for platform evidence until the named owner records the applicable `F2` (emulator) or `F3` (approved native host) receipt and the gate passes on it (item 5). Terminal closure remains owner-only per `docs/planning/e00/workflows.md`.
4. **Platform matrix and dispositions preserved:** `project/platform-matrix.yaml` remains unverified (`status: "not-yet-verified"`, `evidence: null`) for every platform row below, and existing `PLAT-LINUX` (`block-release`) and `PLAT-WINDOWS`, `PLAT-MACOS`, and `PLAT-BSD-NET-IOT-VIRT` (`quarantine-unverified`) failure dispositions remain in force until the gate passes (item 5). This record does not change `project/platform-matrix.yaml`.
5. **What passes a gate:** A receipt on file is not enough. A `PLAT-*` gate passes only on evidence that is at most 30 days old when the gate is evaluated, matches the active `schema_version` and a collector version that is not superseded, and was produced at the tier, evidence grade, and environment of its gate row for the exact platform and architecture claimed. A human reviewer other than the author must approve it. An older receipt is stale and must be re-verified. The rules are in `docs/quality/strategy.md` sections 1, 2, and 5, `docs/quality/define-fixture-grades-verify-acc.md` section 2, and `docs/planning/e01/release.md` section 5 (no inherited parity).

## 3. Gate status per work package

| Work package | Platform matrix rows | F0 offline contract pass | Applicable release gate (gate matrix row) | F2/F3 status |
| --- | --- | --- | --- | --- |
| UAD-E11-WP23 (#826) | `Windows x86-64`, `Windows ARM64` | on file | `PLAT-WINDOWS`: `F3`, `quarantine-unverified` | not verified |
| UAD-E11-WP24 (#827) | `Linux x86-64`, `Linux ARM64` | on file | `PLAT-LINUX`: `F2`, `block-release` | not verified |
| UAD-E11-WP25 (#828) | `macOS Intel`, `macOS Apple Silicon` | on file | `PLAT-MACOS`: `F3`, `quarantine-unverified` | not verified |
| UAD-E11-WP26 (#829) | `Virtual machines` | on file | `PLAT-BSD-NET-IOT-VIRT`: `F2`, `quarantine-unverified` | not verified |
| UAD-E11-WP27 (#830) | `Containers` | on file | `PLAT-BSD-NET-IOT-VIRT`: `F2`, `quarantine-unverified` | not verified |
| UAD-E11-WP28 (#831) | `Hypervisors` | on file | `PLAT-BSD-NET-IOT-VIRT`: `F2`, `quarantine-unverified` | not verified |
| UAD-E11-WP29 (#832) | `Cloud-hosted infrastructure` | on file | `PLAT-BSD-NET-IOT-VIRT`: `F2`, `quarantine-unverified` | not verified |

"F0 offline contract pass" means the offline contract test file for the work package passes and `python3 -B scripts/validation/validate_artifacts.py` exits 0. The command for each work package is in the Offline Verification section of its `docs/platform-support/` spec (section 6, or section 7 for virtual machines), and its contract test file is linked in the header of its `docs/work-packages/UAD-E11-WP2N.md` file.

## 4. What stays open

- The `PLAT-*` gates in the gate matrix stay open, and their failure dispositions remain in force. `PLAT-LINUX` keeps `block-release`: a release that claims Linux platform support is blocked until that gate passes on current `F2` evidence (section 2, item 5). `PLAT-WINDOWS`, `PLAT-MACOS`, and `PLAT-BSD-NET-IOT-VIRT` keep `quarantine-unverified`.
- Work packages `UAD-E11-WP23` through `UAD-E11-WP29` stay open until their gate passes (section 2, item 5) and the named owner closes them.
- No document may claim lab, emulator, or native verification for these platforms from this record.
- **Owner-tracked verification follow-up:** No open repository issue tracks `F2`/`F3` verification at the time of writing. The named owner must open or name an owner-tracked follow-up issue before any platform-support claim.
