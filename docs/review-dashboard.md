# Local review dashboard

The dark dashboard has exactly two review categories:

1. **Matplotlib gallery** (the default page, `#gallery`). These are original scripts
   from the official Matplotlib gallery. Each one runs unchanged, with one added line
   that selects the VisPy2 backend.
2. **GSP / VisPy2 examples** (`#api`). This is a small curated set of programs that
   call the VisPy2 API directly. Each one is drawn by both GSP backends.

Machine checks and your assessment remain separate.

The dashboard runs locally. Desktop buttons open examples on the computer running its server, which may be different from the computer displaying the page. It does not publish a site, install a background service, change Datoviz or send feedback elsewhere.

## Start a prepared review

Use the Python environment containing the candidate `gsp-core`, `gsp-matplotlib`, `gsp-datoviz`, VisPy2 and compatible Datoviz wheels. Desktop Matplotlib needs PySide6; recording generation needs `ffmpeg` and `ffprobe`. Select that interpreter with `VISPY2_REVIEW_PYTHON`:

```console
VISPY2_REVIEW_PYTHON=/path/to/environment/bin/python \
just review-web --media-dir /path/to/review/media --evidence-dir /path/to/review --open
```

The server prints its loopback URL, normally `http://127.0.0.1:8297`. The `--open` option opens that page in a browser. Close examples using their window controls or the page's Stop button. Stop the server with `Ctrl-C`; it also stops examples it owns.

The page binds to loopback and accepts predefined case/backend actions. It exposes no general command execution endpoint. Your notes are saved under `$XDG_STATE_HOME/gsp/review-web`, or `~/.local/state/gsp/review-web` when that variable is unset. `--state-dir` selects another directory. Test runs should use a separate state directory so they cannot become maintainer feedback.

Assessment controls appear above the captured output. Approve, Issue and Defer save in one
click; notes save after a brief typing pause. Check the saved status before leaving the page.
Failed saves keep a browser-local draft and show an error; they are not server-saved feedback.

An authenticated gateway deployment can allow assessment saving while hiding desktop launch
buttons. Those buttons would launch windows on the server computer, not the browser computer.
When reviewing on the server itself, open its printed loopback URL to use Run Matplotlib,
Run Datoviz or Run both. A static exported preview remains view-only.

## AI visual and layout check before handoff

Before asking the maintainer to review or finalizing a release-review bundle, the preparing agent
must inspect the actual candidate captures on both backends, before/after update images, and
representative beginning/middle/end motion frames. Inspect the dashboard at desktop and narrow
widths as well. This is a visual inspection of rendered artifacts, beyond successful rendering,
dimension checks or artifact hashes.

Check full label and tick visibility, outer margins, inter-panel spacing, image/overlay
registration, filled-shape seams and readable text. Colorbars must have a reserved area outside
the DATA plot, with their full ticks and label inside the figure. Check motion and resized
layouts for the same defects. Record artifact hashes, inspected cases and frames, findings and
remaining limits in the review evidence. Repeat affected inspection after changing source,
runtime, layout or media. Unresolved visible defects keep the visual/layout result open even
when automated rendering checks pass.

AI findings do not grant human acceptance. Preserve the maintainer's notes and report which
observations came from the maintainer or the AI check. When the maintainer reports only issues,
record the remainder of that reviewed case as fine; do not infer acceptance of unvisited cases.

## Two categories, retired items

The catalogue of public items lives in `tools/review_categories.py`. The
`API_EXAMPLES` dict lists the GSP / VisPy2 examples, in display order. Each entry
has a plain-language explanation of the API the example shows. Keep it to a few
genuine direct-API examples: no Matplotlib import and no `mpl_bridge`.

Every other case in `tools/review_cases.py` is **retired**. That covers adapted
gallery cases, focused qualification cases, motion recordings, reading/release
decision cards and the earlier focus/increment batches. Retired cases are kept as
scripts, tests and media sources. They are filtered out of the page: they do not
appear in the sidebar, totals, queue or launch/feedback endpoints, and the server
refuses to launch or judge them.

Their saved verdicts stay unchanged in `feedback.json` and are included in
`/api/export`. They are never converted into approvals of the new items. An old link
(for example `#scope` or `#batch=…`) shows *This review item was retired*, with
links to the two categories.

The page title, the brand link and an empty URL hash all open the Matplotlib gallery.

API examples capture up to three states per backend: *Initial*, *Pan first panel*
(a scripted native view change, not physical input) and *Retained update* (a
deterministic first-panel value change). The state buttons switch both backends
together; *Open full size* links point at the hashed capture files. A state is
served only while its file hash matches the current media manifest. Technical
evidence (scripts, machine checks, candidate provenance) is collapsed by default;
the candidate panel reports whether each installed wheel's sources equal the
local GSP/VisPy2 checkout.

## Upstream Matplotlib gallery figures

`--upstream-ready PATH` adds the upstream gallery review. The path names a frozen
`pilot-ready.json` from the corpus runner (`tools/upstream_gallery`,
`vispy2.upstream-gallery-pilot-ready.v1`). Freeze a ready pilot first, so later runner
output cannot change what is being reviewed:

```console
python tools/review_upstream.py freeze --ready /path/to/corpus-runner/pilot-ready.json \
    --output /path/to/bundles/upstream-pilot-ID
```

The copy is hash-checked against the ready manifest, made read-only, and gets its own
`pilot-ready.json`. The server reads it once at startup. Restart it with a new frozen
bundle to switch candidates.

- **One review item per output figure.** Only unchanged originals are shown.
  Curated adaptations, edited demonstrations and harness fixtures are hidden from the
  page, its counts and its media. If the run and the figure disagree, the less
  original classification is used. A recorded source change is never shown as an
  unchanged original.
- **Ready to review first.** The gallery page opens with a batch of at most five
  figures that VisPy2 renders and that have no verdict for this candidate, simplest
  first. *Next figure* moves to the next one. Figures with a current verdict leave
  the queue.
- **Coverage, separately.** *All examples in this pilot* lists every original
  example and figure, including figures VisPy2 cannot draw yet. Those unsupported
  figures stay in this list and never enter the review queue. Example and figure
  counts are reported separately. The pilot is a small sample, not the whole
  gallery.
- **Screenshot review page.** Each figure page opens with a compact title, a *Matplotlib
  gallery page* link (the official page, `https://matplotlib.org` only, new tab) and one
  *Screenshot review* toolbar: Approve, Issue, Reject, Defer, Pending, the saved status,
  *Add note* and *Next figure*. The two screenshots follow directly, sized so the toolbar
  and both images fit a 1366×768 laptop viewport. The toolbar stays at the top while
  scrolling on wide screens and is static on narrow ones. Issue and Reject open the note
  field; notes autosave. A verdict judges the screenshots only; it is not interactive
  acceptance. The optional *Run* controls, history, criteria and technical details come
  after the screenshots. The coverage list links each example to its gallery page.
- **Side by side.** Each figure page shows the Matplotlib Agg reference next to the
  adapter-native Datoviz capture. If there is no native output (unsupported, failed or
  missing dependency), the page shows the runner's diagnostic. Nothing replaces the
  missing image. The page also lists the functional criteria and the figure's known
  differences, collapsed. Technical details (hashes, candidate, logs, unchanged source)
  are collapsed too.
- **Verdicts.** The verdicts are Approve, Issue, Reject, Defer and Pending.
  - Approve is refused without a completed native render whose capture hashes match.
  - A verdict is bound to the exact figure fingerprint: candidate, corpus, source,
    harness, runtime and figure record.
  - With other inputs, the earlier verdict is kept in history and shown as stale. The
    figure returns to Pending.
  - Upstream verdicts are stored in `upstream-feedback.json` in the state directory.
    The legacy `feedback.json` (Accept/Issue/Defer) is never rewritten by them.
    `/api/export` includes both.
- **Run controls.** They send only a figure identity and a mode (reference, native or
  both). The runner's allowlisted registry re-verifies the source bytes and the
  harness. It refuses a mode whose backend did not pass. The windows open on the
  server computer's desktop. Stop terminates the child's process group and removes its
  temporary directory, keeping the log.
- **No launch registry.** If the runner's registry is not in the serving checkout, or
  it refuses the frozen manifests, the controls stay disabled and the page shows why.

`just review-web-check ... --upstream-ready PATH` runs the browser acceptance for this
view in an isolated state. It uses an inert stand-in child, so no windows open. It also
records whether the real registry accepts the frozen run.

## What to review

- **Matplotlib gallery:** does the VisPy2 figure show the same data, labels and layout
  as the original Matplotlib output? Known rendering differences are listed per figure.
- **GSP / VisPy2 examples:** does each backend draw what the API call asks for, and does
  the explanation match what you see?

Cross-backend pixels, fonts, lighting and depth adaptations are not expected to be identical.

If the selected environment needs the desktop Matplotlib toolkit, run `just review-setup` with the same `VISPY2_REVIEW_PYTHON` setting before using its launch button.

Datoviz 3D mouse navigation is experimental. Desktop review children opt into it explicitly; ordinary rendering defaults do not change.

Matplotlib supports direct left-drag panning in 2D and object-grab trackball rotation in 3D.
In both 3D windows, right-drag pans, the wheel zooms and a double-click resets the view. Review
the initial pose and light direction, then rotate through the poles and check that dragging
follows the object naturally. Supported comparison cases supply a caller-owned live layout
provider to refresh consumed layout after resize. Without a provider, a supplied snapshot
becomes stale after resize or scale change; rerender before continuing navigation or queries.

The perspective geometry case requests explicit Lambert sphere shading and world-fixed
front-side lighting. Matplotlib uses individual ray/sphere-shaded stamps and approximate
cross-visual depth ordering; Datoviz uses its compatible native Lambert material and surface
depth. Rotate to inspect occlusion, keeping the documented representative-depth limitations
in mind.

## Generate or refresh media

```console
VISPY2_REVIEW_PYTHON=/path/to/environment/bin/python \
just review-media --output-dir /path/to/review/media
```

Generation runs each backend in an isolated child with timeouts, disables source bootstrap and library overrides, and records the actual installed Python/native payload hashes. It checks capture dimensions and visible content, changing frames, encoded video dimensions/frame count and retained point identity. A successful complete bundle replaces the manifest atomically. Failed generation leaves the previous bundle available and retains logs for diagnosis.

Alternatively, add `--prepare` to the server command to generate media before opening the dashboard. The default recordings contain 48 frames at 12 fps. Media generation can run under a virtual display on a headless Linux machine with a suitable Vulkan driver; desktop launch buttons still need an actual available display on their server computer.

The dashboard checks source/runtime identity and media hashes. Missing or changed inputs mark
machine evidence pending and prevent acceptance of a visual case. An assessment from another
candidate appears as stale/pending, with its notes and history retained. The warning asks for
a fresh judgment of the current output; it does not mean the save failed. Runtime changes can
invalidate every case even when only some images visibly changed. Saved assessments survive
server restarts. Wait for automatic note saving before changing browsers or computers, and
refresh the page after updating media or packages.

Browser acceptance is repeatable with `just review-web-check --media-dir /path/to/review/media --output-dir /path/to/browser-check`, using the same interpreter setting. It needs Playwright and an available Chromium browser, opens bounded native examples and saves screenshots/results in an isolated feedback directory. On headless Linux, run it under a virtual display. It never uses the maintainer's saved assessments.

## Remaining manual acceptance

A view-only static preview can be exported with `python tools/export_review_preview.py --media-dir /path/to/review/media --evidence-dir /path/to/review --output-dir /path/to/new-preview`. It contains recorded visuals, videos, source and evidence, but no launch or feedback-writing endpoint. Assets use relative paths so a private gateway can serve it under a prefix. Protect every page, image, video and evidence download with the gateway's existing owner authentication.

Inspect plot quality, scientific clarity, API usability and live interaction. Machine captures do not close physical GPU, OS window-close, macOS/Windows or HiDPI gates. The existing final Datoviz scientific profile and final artifact/index checks also remain open. No automatic check records a human acceptance.
