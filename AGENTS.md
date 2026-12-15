# AGENTS.md

## Product boundary

- VisPy2 produces typed GSP scenes and does not define protocol semantics.
- Figures, axes, visuals, and scene snapshots contain semantic state only.
- Never import `gsp_matplotlib`, `gsp_datoviz`, or another concrete adapter.
- Blocking display and one-shot export manage a temporary GSP session.
- Non-blocking display and retained interaction require a caller-owned GSP session.
- Do not add remotes, push, tag, publish, or import legacy Git history without owner approval.

## Migration

Record exact source provenance. Preserve semantic behavior, not unpublished legacy import paths.
Validate producer-only installation with `gsp-core` and adapter combinations from built wheels.

## Before committing

Before every commit, stage the intended changes and run `just pre-commit-check`. Do not commit if it fails. If `just format` changes files, inspect and re-stage them before rerunning the check.

## Release-review handoff

Before handing release-review material to the maintainer, perform an AI visual/layout inspection
of the actual candidate images and representative motion frames on both backends, plus the
review page at desktop and narrow widths. Check clipping, plot and guide spacing, colorbar
reserves, overlaps, legibility and rendering seams. Record artifact identities and findings;
capture/hash checks alone do not establish visual readiness. Keep unresolved defects explicit
and AI findings separate from maintainer judgments. Repeat affected checks after changes.
