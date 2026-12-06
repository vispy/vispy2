# First alpha release checks

The [local review dashboard](review-dashboard.md) is ready for maintainer review, with twenty visual cases, three reading decisions, screenshots, scripted videos, source and desktop launch controls. Its additional unattended checks passed source-distribution installation, native teardown regressions and browser feedback/launch behavior. The newest qualification record retains the exact scope and hashes; it does not close the manual gates below.

The first alpha will launch with GSP and final Datoviz v0.4. The [approved feature scope](first-release.md) sets the limit for downstream preparation. Datoviz RC3 is published on PyPI and remains an integration target; final source and artifacts still need acceptance.

The shared checklist and exact RC3 wheel identity are in GSP's `docs/release-readiness.md`. Requested engine changes are recorded in GSP's `docs/datoviz-rc4-requests.md` for RC4 review. No Datoviz source changes are part of this preparation.

The qualification harness runs the gallery and native input checks from copied scripts outside the repositories. It records wheel hashes, imported module paths, native library identity, source state and capture dimensions. Use an exact runtime wheel with `GSP_DATOVIZ_SOURCE=none`; clear library overrides so a checkout cannot supply the runtime by accident.

The 2026-12-04 Linux candidate gate passed 299 VisPy2 and 902 GSP installed-wheel tests without skips, sixteen 800×600 gallery captures, the six launch examples on both backends, Matplotlib vector output and all three installation combinations. The [qualification history](../QUALIFICATION.md) records exact tested commits and artifact identity. These results leave the manual and platform gates below open.

The December 6 published-wheel gate passed 316 VisPy2 and 906 GSP installed-wheel tests without skips, sixteen gallery captures, automated native input/update/query checks and three fresh installation combinations. The runtime resolved from PyPI; all four project source archives rebuilt and all eight distributions passed Twine. These results are recorded separately in the [qualification history](../QUALIFICATION.md).

## Local release checks

- Producer-only installation constructs scenes without Matplotlib or Datoviz adapters.
- The six launch examples execute through installed wheels on both backends; Matplotlib SVG/PDF output is checked separately.
- The native gallery checks panel geometry, scientific grids, retained point updates and bounded queries.
- `examples/check_live_input.py` exercises raw native gestures, horizontal and vertical mixed panels, hosted resize and callback teardown. It enables experimental 3D only inside its process and does not grant human-review acceptance.
- Ordinary CI validates source, types, docs and installed wheels. Candidate CI accepts a full engine source SHA or an HTTPS runtime-wheel URL plus its required SHA256. Source-build evidence remains distinct from runtime-wheel evidence.

## Gates before publication

Complete the manual paired-window review, supported-platform artifact checks and Datoviz's existing mandatory final profile. Resolve or explicitly retain the experimental 3D mouse-navigation boundary. Published Datoviz RC3 has no retained title API. The approved RC4 title slice and optional GSP adaptation now have local implementation; exact-candidate evidence and maintainer acceptance govern release promotion.

Rebuild and qualify the exact final package versions. The published RC3 runtime resolves from PyPI with local downstream wheels; the December 6 qualification records that artifact separately from the December 4 candidate. GSP and VisPy2 remain unpublished, so fully index-only installation awaits their coordinated publication. Local Linux software-renderer checks cannot establish physical-platform interaction or final release acceptance. No tag, upload, hosted workflow run or publication has been performed by this preparation.
