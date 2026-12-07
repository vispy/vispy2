# Qualification history

Qualification records are immutable snapshots. The newest source/documentation gate appears first;
the original producer-only bootstrap remains below with its exact artifact hashes.

## 2026-12-07 integrated review fixes

GSP `d7958cc` and VisPy2 `d9ecf1d` are integrated into their main branches, with passing
[GSP CI](https://github.com/vispy/gsp/actions/runs/47809598915),
[VisPy2 CI](https://github.com/vispy/vispy2/actions/runs/47810210617), and
[published-RC3 compatibility](https://github.com/vispy/vispy2/actions/runs/47810210641).

The local installed-wheel review passed 1,040 GSP and 335 VisPy2 tests; generic suites skipped
16 and 5 opt-in native cases, covered by separate passing 22-test and 19-test gates. The final
test-only VisPy2 follow-up passed 337 tests and rebuilt a byte-identical producer wheel.
The maintainer accepted the updated mesh/sphere/vector example with approximate Matplotlib
depth. Still images, representative motion frames and desktop/narrow review layouts received
AI inspection; Qt callback checks covered drag and consumed-layout resize.

This review used the Datoviz development wheel from `9a4178116`, native SHA256
`8c66fa3694431466f2c5f11de9a2f15b87fe8afbe7c40429b87e78782f381431`.
It is not the finished RC4 build. The portable
[integration record](https://github.com/vispy/gsp/blob/main/conformance/qualification/2026-12-07-main-integration.json)
records exact wheel identities and the remaining native/platform/release gates. Historical
records below remain unchanged.

## 2026-12-06 published RC3 wheel

Fresh local GSP and VisPy2 distributions passed against the published PyPI Datoviz `0.4.0rc3` Linux x86_64 wheel, SHA256 `ee760631a8e8f4382c710fd4be62aa4655d275d6b5d9621ce288e24df41eef95`. This artifact differs from the December 4 candidate; earlier records remain unchanged.

Installed-wheel suites passed **906 GSP and 316 VisPy2 tests, without skips**, including the six launch examples on both backends and Matplotlib vector output. The gallery validated sixteen 800×600 captures plus retained updates, bounded queries, mesh picking, scientific grids and automated native drag/wheel, mixed-panel routing, resize and teardown. All 83 Python/typing payload files matched their current source files byte-for-byte; product imports and the native library came from the wheel environment.

Four source archives rebuilt successfully, all eight distributions passed Twine, and fresh producer-only, Matplotlib and combined installations passed. A separate install check resolved the runtime from PyPI with only local downstream wheels supplied. The GSP workspace lock now includes RC3 and passes `uv lock --check`; both strict documentation builds passed.

GSP `conformance/qualification/2026-12-06-published-rc3.json` binds exact source commits, artifact hashes, installed import paths and logs. Logs, wheels, capture manifests and scripts remain in the sibling `qualification/2026-12-06-published-rc3/` directory. Initial harness copies omitted documentation; corrected copies passed without product changes.

This gate used Linux Mesa lavapipe under Xvfb. Physical-platform and human GUI acceptance, experimental 3D navigation review, engine final-profile work and final-artifact qualification remain open. GSP and VisPy2 remain unpublished; fully index-only downstream installation is still pending. No commit, push, tag or publication occurred.

## 2026-12-04 dark dashboard and unattended checks

The dashboard implementation at `7554d6a` adds twenty visual cases, three reading decisions, code, desktop launch/stop controls and persistent fingerprint-bound feedback. Media generation produced 41 PNGs and ten four-second scripted videos through the installed Matplotlib and Datoviz adapters. These are programmatic demonstrations, not physical interaction recordings.

The source-distribution qualifier rebuilt all four package wheels from their supplied source archives, then passed producer-only, Matplotlib and combined fresh installations, dependency/license/import-boundary checks and both backends' PNG smoke. The refreshed exact-wheel gallery passed sixteen captures; installed tests passed 906 GSP and 320 VisPy2 tests without skips. The final source suite passed 321 tests after adding the shutdown guard.

Browser acceptance passed video playback, before/after zoom, readable documents, native backend launch, native Stop, notes surviving reload and edits typed during a pending save, with no JavaScript errors or mobile overflow. Stale-tab and closed-workspace regression checks passed. Test assessments stayed in isolated QA directories; none is a maintainer verdict.

GSP `conformance/qualification/2026-12-04-review.json` records hashes, runtime identity and exclusions. Generated artifacts, screenshots, logs and the one-command startup helper are outside Git in the sibling `qualification/2026-12-04-review/` directory. The [dashboard guide](docs/review-dashboard.md) provides portable commands. Datoviz remained unchanged; no push, tag or publication occurred.

## 2026-12-04 coordinated alpha RC3 wheel gate

VisPy2 `e11080c6ea357f531dffbc4ade3357abbbd70412` and GSP `5d8346c0d4905b1337f2a57ca9eb616d6bad4499` passed current installed-wheel qualification against the existing Linux x86_64 Datoviz RC3 candidate from source archive `c6e9671a2362a47a85cdede9860e84ffb29252d1`. The runtime wheel SHA256 is `ad3edebca1961a2d5391fd69813ac1d24c78955600349c292433619e334da36c`.

| Check | Result |
| --- | --- |
| VisPy2 installed-wheel suite | 299 passed, none skipped; all six launch examples on both backends |
| GSP installed-wheel suite | 902 passed, none skipped |
| Gallery | 16 validated 800×600 captures |
| Retained updates and queries | Stable native identity, changed pixels, fresh HIT/MISS and explicit unsupported/stale results |
| Live input automation | Real native routers, initial drag and wheel, horizontal/vertical mixed panels, hosted resize and bounded shutdown |
| Output | Both backends' PNGs; Matplotlib SVG/PDF; explicit Datoviz vector-output rejection |
| Installation | Producer-only, Matplotlib and combined extras resolved from candidate wheels |
| Distribution checks | Four wheels and four source archives passed Twine; source payloads, SPDX license and metadata verified |

The full portable manifest is in GSP `conformance/qualification/2026-12-04-rc3.json`. Logs, artifacts and environments are in the sibling `qualification/2026-12-04-rc3/` directory. Product imports came from installed or isolated unpacked wheels, with source bootstrap and library overrides disabled. Checkouts were clean during the gallery gate.

The runtime was Mesa lavapipe under Xvfb, not physical platform acceptance. Native OS close, HiDPI and human interaction review remain pending; live View3D remains experimental. A supplied fixed layout must be rerendered after resize or scale changes. These results do not publish packages or accept the final coordinated release. See [release readiness](docs/release-readiness.md).

## Permanent mixed-panel installed-wheel gate

Date: 2026-09-21

VisPy2 commit `e9e3c56385135547a55d63a03f8c02159f29d714` and GSP commit
`43f67b1bddc3212d791435c243090001e042ba1f` make the mixed 2D/3D scene a permanent
installed-wheel gallery case. The gate also used the exact local Datoviz candidate wheel built
from clean commit `c54f5c24ce32d09990ce86346a8bb0e112548ca1`.

| Gate | Result |
|---|---|
| Complete GSP source pytest | 837 passed |
| Complete VisPy2 source pytest | 135 passed |
| Fresh exact-wheel gallery set | 16 Matplotlib/Datoviz captures validated |
| Mixed-panel rerender | 640×360 warmup and 800×600 final capture passed on both backends |
| Mixed-panel routing | two panel/view identities, two visual attachments, and explicit allocations passed |
| Query and lifecycle evidence | valid-panel hit or structured unsupported, invalid-panel unsupported, closed-session rejection passed |

The harness copied the gallery scripts outside both source trees and loaded all five distributions
from its isolated wheel site. The two new captures prove that each backend placed the 2D red point
and 3D blue mesh in the intended resolved plot rectangle. Matplotlib returned the expected 2D
point hit. Datoviz explicitly returned `unsupported` because its adapter does not support data-space
query coordinates; this is accepted adaptation evidence, not a simulated hit. Both backends rejected
the missing-panel query structurally and rejected rendering after session teardown.

| Artifact | SHA-256 |
|---|---|
| `gsp_core-0.2.0a1-py3-none-any.whl` | `9b9cb29f3dba7a7b2c27306bcbff78b27be0fcaf646513189e13639a9d267010` |
| `gsp_matplotlib-0.2.0a1-py3-none-any.whl` | `26780a8347ad44235349ab7b61fc07ffb32865b52fb9733df22088812e4cca73` |
| `gsp_datoviz-0.2.0a1-py3-none-any.whl` | `628eff3be884ae16f556ad771d27c848cd529b2ecd35d219e1ef2bbb22bada06` |
| `vispy2-0.2.0a1-py3-none-any.whl` | `28ffcb63b9e6526edb880ab6188e2feedbab4aa62d3e00c5c45e1385adee3fae` |
| `datoviz-0.4.0rc2-py3-none-linux_x86_64.whl` | `fcfb110fda7c2470ace8a34125df1b7bffc73c5a923b4a965beb0766bbf38990` |

The Datoviz filename retains the existing `rc2` package metadata and the wheel is a local Linux
qualification artifact. This gate does not claim an RC3 version bump, portable repaired wheel,
tag, publication, or release.

## ADR-0036 multi-panel producer gate

Date: 2026-09-20

VisPy2 commit `19d163cf9d1a2b875ef380795740df31caaf82e2` lowers mixed 2D/3D multi-axis figures to deterministic explicit panel allocations and GSP view collections. It was validated with GSP commit `44f040fb1886ed8ad5e45a38b6dd699d4b688fde`.

| Gate | Result |
|---|---|
| VisPy2 source pytest | 129 passed |
| Strict mypy | 4 source files clean |
| Ruff and strict MkDocs | passed |
| Complete GSP source pytest | 831 passed |
| Fresh installed-wheel gallery set | 14 Matplotlib/Datoviz captures validated |

The gallery gate installed newly built `gsp-core`, `gsp-matplotlib`, `gsp-datoviz`, and `vispy2` wheels into an isolated project site. Datoviz itself came from the clean source checkout at `e0d7df24e21a39d4091cd4084f7a15d13efb7747`; this is not an exact Datoviz runtime-wheel claim. Headless GLFW initialization warnings did not prevent offscreen capture validation.

| Artifact | SHA-256 |
|---|---|
| `gsp_core-0.2.0a1-py3-none-any.whl` | `b31eb45f0f59f8a06699bf0026c41c5ccebd6b8051408892aa9261ee51ea4f15` |
| `gsp_matplotlib-0.2.0a1-py3-none-any.whl` | `fcfbbae7d0c24c66bef07022fbe5b733242b8bdea03ac9d45984ace0031f2f53` |
| `gsp_datoviz-0.2.0a1-py3-none-any.whl` | `a6e53da04bdb347cfd868f05c17025e150a47870629f03151b09c43eae27b7ac` |
| `vispy2-0.2.0a1-py3-none-any.whl` | `f856875606fdc3121d6fdbdc85703fe3a041d7ca34683e33e4aee8e2d633baa2` |

## M305 P038 canonical producer-boundary gate

Date: 2026-07-30

The unpublished P038 working tree emits identity-only panels plus required explicit scene layout,
owns producer-only feature discovery through exact `vispy2.emit.*` values, and no longer places
producer identifiers in the GSP wire/session capability namespace.

| Gate | Result |
|---|---|
| VisPy2 source pytest | 126 passed |
| strict mypy | 4 source files clean |
| Ruff | source, tests, and examples clean |
| strict MkDocs | passed |
| Fresh installed-wheel set with GSP | 928 passed |
| Emission feature import smoke | exact local feature values passed |

The installed-wheel gate used Matplotlib 3.11.1 and NumPy 2.5.1. No version, tag, push,
publication, or merge operation was performed.

## M303 pre-release mechanical correction gate

Date: 2026-07-30

Committed VisPy2 head: `c60d9941ee2c2b88203a86c653c5b83b3df8f9bc`.

Committed GSP head: `aee00ca22f52b8168ab6d5e6ceb877b218452729`.

| Gate | Result |
|---|---|
| VisPy2 source pytest with Matplotlib 3.11.1 | 124 passed |
| strict mypy | 3 source files clean |
| Ruff | source, tests, and examples clean |
| documentation validation | 30 Python blocks compiled; 64 local links resolved |
| strict MkDocs | passed with recorded informational checkout-link notices |
| intended publication set from isolated wheels | 628 passed, one Datoviz-only conformance module skipped |
| installed semantic example | passed from `site-packages` |
| Twine and wheel contents | passed without warnings |
| packaged license | SPDX `BSD-3-Clause` and LICENSE present |

The brittle 10,000-exact-pixel flat-Lambert assertion was replaced by a normalized semantic check:
the rendered face colors occupy a substantial total mesh footprint and each contributes a
material fraction of that footprint. This passes across the declared Matplotlib 3.10–3.x range
without weakening the requirement for two visible face tones.

The intended first ordinary publication set contains `gsp-core`, `gsp-matplotlib`, and `vispy2`.
The `datoviz` extra is intentionally absent until a compatible runtime is ordinarily resolvable;
local `gsp-datoviz` development and native qualification remain supported separately.

| Artifact | SHA-256 |
|---|---|
| `vispy2-0.2.0a1-py3-none-any.whl` | `460ca0bc69b2b935d0e45ac178a05bc1b2446d62ea1d99a6bfe19816edff0f71` |

This gate performs no version, tag, push, or publication operation. P038 still blocks the
independent Panel and producer-capability protocol refactor.

## Current committed-head source and documentation gate

Date: 2026-07-28

The committed VisPy2 head `0f6c78e3032ab6fbe47389a3faae308e5d8c0845` was exported to a
temporary directory rather than tested from the working tree. The sibling committed GSP head was
`fd20c94264bf8893eed6c27e35966ff0397f14cb`. CPython 3.13.4 imported VisPy2 from the exported
`src` directory, excluding concurrent uncommitted working-tree changes.

| Gate | Result |
|---|---|
| VisPy2 pytest | 116 passed |
| strict mypy | 3 source files, no issues |
| Ruff | source, tests, and examples passed |
| documentation validation | 32 Python blocks compiled; 59 local links resolved across both exported repositories |
| wheel build | `vispy2-0.2.0a1-py3-none-any.whl` built successfully with `uv build --wheel` |
| wheel SHA-256 | `c0c473b18c0fc34e6b9a83d7192d819b43e958761319e761f0ba641d7292fc8f` |

This is a committed-head source, documentation, and build gate. It does not supersede M292's
four-wheel import isolation, cross-backend artifacts, native lifecycle evidence, or owner review;
those exact historical claims remain in
[`examples/artifacts/M292-EXACT-WHEEL-QUALIFICATION.md`](examples/artifacts/M292-EXACT-WHEEL-QUALIFICATION.md).

The default shell `python` is an unrelated Python 3.12 environment and is not a valid VisPy2
qualification interpreter. The apparent ndarray typing failure observed there was not reproducible
under the required Python 3.13 environment.

## Original local bootstrap

Date: 2026-07-22

The unpublished `vispy2==0.2.0a1` wheel was installed with the built `gsp-core` wheel in an
isolated environment containing no adapter. All 10 producer tests and the backend-neutral semantic
example pass. Strict mypy passes for all three source files and Ruff passes.

Local wheel resolution for both `vispy2[matplotlib]` and `vispy2[datoviz]` succeeds when the built
GSP artifacts are supplied. One unchanged `Figure.to_scene()` snapshot rendered through both
provider interfaces: the Matplotlib PNG was 10,617 bytes and the Datoviz PNG was 24,280 bytes.
Datoviz used the explicit local development checkout at commit
`be7f2a80354c25e85bab88c85f5ea7340975b569`; this is not a published dependency claim.

| Artifact | SHA-256 |
|---|---|
| `vispy2-0.2.0a1-py3-none-any.whl` | `637b73fe6755b838744042024bf90e6255bc1491e342e325505fc2abd1ab9730` |
| `vispy2-0.2.0a1.tar.gz` | `04da53ac8e2676d53c43c8a9274729c6aa6518c816dc5eb0e9434724c539dd40` |
| qualified `gsp-core` wheel | `727ec6d12078b8abf2aa1f3eebc6373704eba6a2e17b5c98256c9e8f37e607cc` |
