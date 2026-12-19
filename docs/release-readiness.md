# First alpha release checks

The [local review dashboard](review-dashboard.md) is ready for maintainer review, with twenty visual cases, three reading decisions, screenshots, scripted videos, source and desktop launch controls. Its additional unattended checks passed source-distribution installation, native teardown regressions and browser feedback/launch behavior. The newest qualification record retains the exact scope and hashes; it does not close the manual gates below.

VisPy2 `2.0.0a1`, GSP `1.0.0a1` and Datoviz `0.4.0rc4` were published on PyPI
on 19 December 2026. See [installation](installation.md) for pinned index-only installs.
Stable releases require external feedback and separate qualification. The
[approved feature scope](first-release.md) records the first-alpha boundary.

The sections below preserve earlier candidate checks and outstanding gates as recorded
during release preparation. They are historical evidence, not the current publication status.
The [qualification history](../QUALIFICATION.md) records exact tested artifacts.

## Current candidate checks

Use the GSP commit in `.github/gsp-revision` with the matching Datoviz candidate wheel.
Run `tools/qualify_distributions.py` on the source archives and wheels to check four
installations independently. The producer alone must build a scene. The Matplotlib-only,
Datoviz-only and combined environments must export figures. The Datoviz-only check
also exercises the default `figure.show()` route with the blocking loop suppressed.

For live checks, open a window from terminal IPython, edit the figure at the prompt,
and confirm that closing the window leaves the prompt usable. Include Matplotlib
with interactive mode off and the native Datoviz backend.

### Desktop window check

From a clean combined wheel environment on Linux, install Pillow and the X11
tools Xvfb, xauth, xprop, xwininfo and libXtst. Run these commands from the
VisPy2 checkout. Keep the results with the wheel hashes and record skipped tests.

```console
python -I tools/check_desktop_3d.py
xvfb-run -a python -I examples/check_live_input.py
VISPY2_TEST_LAUNCH_BACKENDS=matplotlib,datoviz REVIEW_NATIVE_LAYOUT_TESTS=1 \
  xvfb-run -a python -m pytest -q -rs tests/test_launch_examples.py tests/test_review_media.py
```

The first command opens disposable X11 windows and exercises both projections.
It checks visible movement, camera state, picking after an orbit, zoom, reset,
mesh uploads and window close. The second injects native events into single
and mixed panels. Neither replaces the physical laptop checks. The wheel
probe records the loaded library, capability snapshot and supported controls.
A successful import or PNG export alone cannot establish that input works.

## December 7 review baseline

The December 7 code baseline is GSP `d7958cc` paired with VisPy2 `d9ecf1d`, integrated directly
into `main` after passing review-branch CI. The corresponding main-branch
[GSP CI](https://github.com/vispy/gsp/actions/runs/47809598915),
[VisPy2 CI](https://github.com/vispy/vispy2/actions/runs/47810210617), and published-RC3
[compatibility check](https://github.com/vispy/vispy2/actions/runs/47810210641) passed.
VisPy2 pins the GSP revision in `.github/gsp-revision`. The final VisPy2 commit fixes only a
process-cleanup test race; its wheel is byte-identical to reviewed `8fda895`.

The updated mesh/sphere/vector example was accepted by the maintainer with documented
approximate Matplotlib depth. Other earlier decisions remain attached to their reviewed
candidates. AI inspection covered the new stills, representative motion frames and dashboard
at desktop/narrow widths; automated Qt checks covered drag and resize with a live layout
provider. These checks do not establish all physical platforms or strict Matplotlib depth.

The local review used a development Datoviz wheel from `9a4178116`. It does not qualify the
independent RC4 lane's newer source or final wheel. Obtain that lane's selected build, record
its hash, and repeat affected qualification before freezing the release. The portable
[integration record](https://github.com/vispy/gsp/blob/main/conformance/qualification/2026-12-07-main-integration.json)
keeps this development-wheel evidence separate from published RC3 compatibility.

The [December 8 review follow-up](review-followup.md) records the current maintainer issues, investigation outcomes, and remaining acceptance checks.

## Historical artifact checks

The qualification harness runs the gallery and native input checks from copied scripts outside the repositories. It records wheel hashes, imported module paths, native library identity, source state and capture dimensions. Use an exact runtime wheel with `GSP_DATOVIZ_SOURCE=none`; clear library overrides so a checkout cannot supply the runtime by accident.

The 2026-12-04 Linux candidate gate passed 299 VisPy2 and 902 GSP installed-wheel tests without skips, sixteen 800×600 gallery captures, the six launch examples on both backends, Matplotlib vector output and all three installation combinations. The [qualification history](../QUALIFICATION.md) records exact tested commits and artifact identity. These results leave the manual and platform gates below open.

The December 6 published-wheel gate passed 316 VisPy2 and 906 GSP installed-wheel tests without skips, sixteen gallery captures, automated native input/update/query checks and three fresh installation combinations. The runtime resolved from PyPI; all four project source archives rebuilt and all eight distributions passed Twine. These results are recorded separately in the [qualification history](../QUALIFICATION.md).

## Local release checks

- Producer-only installation constructs scenes without Matplotlib or Datoviz adapters.
- The six launch examples execute through installed wheels on both backends; Matplotlib SVG/PDF output is checked separately.
- The native gallery checks panel geometry, scientific grids, retained point updates and bounded queries.
- `examples/check_live_input.py` exercises raw native gestures, horizontal and vertical mixed panels, hosted resize and callback teardown. This exercises the default settings with simulated events. Also run the desktop window check above.
- Ordinary CI validates source, types, docs and installed wheels. Candidate CI accepts a full engine source SHA or an HTTPS runtime-wheel URL plus its required SHA256. Source-build evidence remains distinct from runtime-wheel evidence.

## Historical gates before publication

Complete the manual paired-window review, supported-platform artifact checks and Datoviz's existing mandatory final profile. Verify live 3D controls without feature overrides. Published Datoviz RC3 has no retained title API. The approved RC4 title slice and optional GSP adaptation now have local implementation; exact-candidate evidence and maintainer acceptance govern release promotion.

Rebuild and qualify the exact RC4 and alpha package versions. The published RC3 runtime resolves from
PyPI with local downstream wheels; that is separate from finished RC4 qualification. At the time of this preparation, GSP and
VisPy2 were unpublished and index-only installation awaited coordinated publication.
Local Linux checks do not establish macOS/Windows, monitor transitions or final acceptance.

Before rebuilding, synchronize GSP sibling versions, VisPy2's core dependency and extras, the
Datoviz requirement and the paired CI revision. Publish the selected Datoviz runtime before
consumers that require it, then GSP core, its adapters, and VisPy2. Tags and uploads need
explicit maintainer authorization. After publication, verify index-only producer, Matplotlib
and Datoviz installations. No release tag or package upload is implied by green CI.
