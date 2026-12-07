"""Qualify the experimental offscreen bridge with independent Agg references.

Run with --backend matplotlib or --backend datoviz in an installed-wheel
environment. Timings include capture/readback and are not GPU-only timings.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter
from typing import Any

import gsp
from gsp import FrameReason
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from PIL import Image

from vispy2.mpl_bridge import bridge_figure


def make_figure(case: str, points: int) -> Figure:
    figure = Figure(figsize=(6, 4), dpi=100, facecolor="#162031")
    axes = figure.subplots(1, 2, sharex=True) if case == "shared" else [figure.subplots()]
    if case == "shared":
        figure.subplots_adjust(left=0.13, right=0.97, bottom=0.15, wspace=0.65)
    for ax in np.atleast_1d(axes):
        ax.set_facecolor("#202d42")
        ax.tick_params(colors="#e0e9fa")
        ax.set_xlabel("Measured position", color="#e0e9fa")
        ax.set_ylabel("Response", color="#e0e9fa")
        ax.set_title(case.replace("-", " ").title(), color="#e0e9fa")
        if case in ("scatter", "shared"):
            x = np.linspace(0, 10, points)
            ax.scatter(x, np.sin(x), s=30, color="#f0a047", edgecolors="none", zorder=2)
            ax.grid(alpha=0.25)
        else:
            pixels = np.array(
                [
                    [[255, 40, 30, 255], [20, 220, 90, 255]],
                    [[40, 100, 255, 255], [240, 190, 20, 100]],
                ],
                dtype=np.uint8,
            )
            ax.imshow(
                pixels,
                interpolation="nearest",
                origin="upper" if case in ("image-upper", "translucent-mixed") else "lower",
                extent=(0, 10, -1, 1),
                aspect="auto",
                alpha=0.6 if case == "translucent-mixed" else None,
            )
            if case == "translucent-mixed":
                ax.scatter([2, 8], [0.5, -0.5], s=180, color="#f0a047", edgecolors="none")
    return figure


def capture(result: Any, backend: str) -> np.ndarray:
    if backend == "matplotlib":
        result.figure.canvas.draw()
        return np.asarray(result.figure.canvas.buffer_rgba()).copy()
    return np.asarray(Image.open(BytesIO(result.capture_png_bytes())).convert("RGBA"))


def qualify(
    backend: str, output: Path, points: int = 256, *, fast_layout: bool = True
) -> list[dict[str, Any]]:
    output.mkdir(parents=True, exist_ok=True)
    reports = []
    for case in ("scatter", "image-upper", "image-lower", "shared", "translucent-mixed"):
        source = make_figure(case, points)
        canvas = FigureCanvasAgg(source)
        canvas.draw()
        reference = np.asarray(canvas.buffer_rgba()).copy()
        with gsp.open_session(backend=backend) as session:
            start = perf_counter()
            with bridge_figure(source, fast_layout=fast_layout) as bridge:
                assert bridge.scene.visuals, "positive control: no accelerated data emitted"
                assert any(row["route"] == "gpu" for row in bridge.route_report)
                result = bridge.render(session)
                initial = capture(result, backend)
                first_content_s = perf_counter() - start
                Image.fromarray(reference).save(output / f"{case}-reference.png")
                Image.fromarray(initial).save(output / f"{case}-initial.png")
                assert initial.shape == reference.shape
                error = float(np.abs(initial.astype(float) - reference).mean())
                assert error < 7, (case, backend, error)
                # Large flat image interiors prove row orientation and alpha,
                # independently of the extractor's own extent calculations.
                if case.startswith("image"):
                    ax = source.axes[0]
                    for x, y in ((2, -0.5), (2, 0.5), (8, -0.5), (8, 0.5)):
                        px, py = ax.transData.transform((x, y)).astype(int)
                        py = reference.shape[0] - py
                        np.testing.assert_allclose(initial[py, px], reference[py, px], atol=3)
                if case == "translucent-mixed":
                    assert len(bridge.scene.visuals) == 1, bridge.route_report
                    assert any(
                        row["route"] == "cpu" and "translucent" in row["reason"]
                        for row in bridge.route_report
                    ), bridge.route_report
                    for x, y in ((2, 0.5), (8, -0.5)):
                        px, py = source.axes[0].transData.transform((x, y)).astype(int)
                        py = reference.shape[0] - py
                        np.testing.assert_allclose(
                            initial[py, px, :3],
                            (240, 160, 71),
                            atol=3,
                            err_msg="opaque point must remain in front of the translucent image",
                        )
                data_ids = tuple(id(v) for v in bridge.scene.visuals)
                views = list(bridge.scene.views2d)
                views[0] = replace(views[0], x_range=(1, 8))
                start = perf_counter()
                receipt = session.refresh_frame(
                    expected_revision=0,
                    source_generation=0,
                    views2d=tuple(views),
                    reason=FrameReason.NAVIGATION,
                )
                assert receipt is not None and receipt.revision == 1
                navigated = capture(result, backend)
                warm_with_readback_s = perf_counter() - start
                assert tuple(id(v) for v in bridge.scene.visuals) == data_ids
                Image.fromarray(navigated).save(output / f"{case}-navigation.png")
                # Generate a fresh reference independently, including shared axes.
                source.axes[0].set_xlim(1, 8)
                canvas.draw()
                expected_navigation = np.asarray(canvas.buffer_rgba()).copy()
                Image.fromarray(expected_navigation).save(
                    output / f"{case}-navigation-reference.png"
                )
                nav_error = float(np.abs(navigated.astype(float) - expected_navigation).mean())
                assert nav_error < 7, (case, backend, "navigation", nav_error)
                reports.append(
                    {
                        "case": case,
                        "backend": backend,
                        "timing_scope": "warm imports/fonts; bridge construction and waited capture",
                        "points": points if case in ("scatter", "shared") else None,
                        "route_report": bridge.route_report,
                        "startup_report": bridge.startup_report,
                        "initial_mean_abs_rgba_error": error,
                        "navigation_mean_abs_rgba_error": nav_error,
                        "bridge_and_first_capture_s": first_content_s,
                        "warm_navigation_with_capture_s": warm_with_readback_s,
                        "producer_timings": dict(bridge.timings),
                    }
                )
    (output / "report.json").write_text(json.dumps(reports, indent=2) + "\n")
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--points", type=int, default=256)
    parser.add_argument("--full-layout", action="store_true", help="force the full Agg baseline")
    args = parser.parse_args()
    print(
        json.dumps(
            qualify(args.backend, args.output, args.points, fast_layout=not args.full_layout),
            indent=2,
        )
    )
