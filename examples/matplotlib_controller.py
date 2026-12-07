"""Host a fixed Matplotlib figure with live pan, zoom and resize.

Without --output or --frames this opens a window: the source figure follows each
accepted view. --output runs a bounded offscreen sequence (initial, navigation,
odd-sized resize at scale 1.25) and compares every capture with a freshly built
Agg figure. Captures read back accepted frames; they do not show that a window
presented them.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from typing import Any

import gsp
from gsp import FrameReason
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from PIL import Image

from vispy2.mpl_bridge import MatplotlibController, bridge_figure

DPI = 100
# One uniquely colored point and image cell give independent registration marks.
MARKS = {"scatter_mark": (255, 0, 255), "image_cell": (0, 255, 0)}


def make_figure() -> Figure:
    """Return a dark figure with fixed scatter and image data on separate axes."""
    figure = Figure(figsize=(8, 6), dpi=DPI, facecolor="#162031")
    # Fractional placement keeps each plot inside its panel at other sizes.
    left = figure.add_axes((0.11, 0.12, 0.35, 0.78))
    right = figure.add_axes((0.61, 0.12, 0.35, 0.78))

    x = np.linspace(0.25, 9.75, 80)
    positions = np.column_stack((x, np.sin(x)))
    positions = np.vstack((positions, (5.0, 0.9)))
    colors = np.tile((240, 160, 71, 255), (len(positions), 1))
    colors[-1, :3] = MARKS["scatter_mark"]
    sizes = np.full(len(positions), 30.0)
    sizes[-1] = 140.0
    left.scatter(*positions.T, s=sizes, c=colors / 255, edgecolors="none", zorder=2)
    left.set_xlim(0, 10)
    left.set_ylim(-1.6, 1.6)
    left.grid(alpha=0.25)

    rows, columns = np.mgrid[0:6, 0:8]
    pixels = np.stack(
        (30 + 12 * rows, 40 + 8 * columns, 110 + 15 * columns, np.full((6, 8), 255)), axis=2
    ).astype(np.uint8)
    pixels[2, 3, :3] = MARKS["image_cell"]
    right.imshow(
        pixels, interpolation="nearest", origin="lower", extent=(0, 8, 0, 6), aspect="auto"
    )

    for ax, title in ((left, "Measured samples"), (right, "Detector image")):
        ax.set_facecolor("#202d42")
        ax.tick_params(colors="#e0e9fa")
        for spine in ax.spines.values():
            spine.set_color("#8493ad")
        ax.set_title(title, color="#e0e9fa")
        ax.set_xlabel("Position", color="#e0e9fa")
        ax.set_ylabel("Response" if ax is left else "Row", color="#e0e9fa")
    return figure


def capture(result: Any, backend: str) -> np.ndarray:
    if backend == "datoviz":
        return np.asarray(Image.open(BytesIO(result.capture_png_bytes())).convert("RGBA"))
    result.figure.canvas.draw()
    return np.asarray(result.figure.canvas.buffer_rgba()).copy()


def reference(limits: list[tuple], width: int, height: int, dpi: float) -> np.ndarray:
    """Draw a new figure at the requested limits and physical size with Agg alone."""
    figure = make_figure()
    canvas = FigureCanvasAgg(figure)
    figure.set_dpi(dpi)
    inches = np.array([width, height]) / dpi
    figure.set_size_inches(inches)
    observed = canvas.get_width_height()
    if observed != (width, height):
        figure.set_size_inches(
            np.where(np.array(observed) < (width, height), np.nextafter(inches, np.inf), inches)
        )
    for ax, (xlim, ylim) in zip(figure.axes, limits, strict=True):
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()).copy()


def centroid(pixels: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    mask = np.abs(pixels[..., :3].astype(int) - color).max(axis=2) <= 40
    assert mask.sum() >= 20, f"registration mark {color} is missing"
    return np.array(np.nonzero(mask))[::-1].mean(axis=1)


def check(
    name: str,
    result: Any,
    backend: str,
    output: Path,
    limits: list[tuple],
    framebuffer: tuple[int, int],
    dpi: float,
) -> dict[str, Any]:
    """Save one capture with its reference, then compare size, pixels and marks."""
    actual = capture(result, backend)
    expected = reference(limits, *framebuffer, dpi)
    Image.fromarray(actual).save(output / f"{name}.png")
    Image.fromarray(expected).save(output / f"{name}-reference.png")
    assert actual.shape == expected.shape == (framebuffer[1], framebuffer[0], 4), (
        name,
        actual.shape,
        expected.shape,
    )
    error = float(np.abs(actual.astype(float) - expected).mean())
    assert error < 7, (name, backend, "mean absolute RGBA error", error)
    offsets = {}
    for mark, color in MARKS.items():
        offset = float(np.linalg.norm(centroid(actual, color) - centroid(expected, color)))
        assert offset <= 1.5, (name, backend, mark, "centroid offset", offset)
        offsets[mark] = offset
    return {
        "step": name,
        "framebuffer": list(framebuffer),
        "output_dpi": dpi,
        "limits": limits,
        "mean_abs_rgba_error": error,
        "centroid_offset_px": offsets,
    }


def source_limits(figure: Figure) -> list[tuple]:
    return [
        (tuple(map(float, ax.get_xlim())), tuple(map(float, ax.get_ylim()))) for ax in figure.axes
    ]


def navigate(bridge: MatplotlibController, session: Any, figure: Figure, limits: list) -> Any:
    """Request new limits for both panels as one frame."""
    views = list(bridge.scene.views2d)
    for ax, (xlim, ylim) in zip(figure.axes, limits, strict=True):
        index = next(
            i
            for i, view in enumerate(views)
            if np.allclose(view.x_range, ax.get_xlim()) and np.allclose(view.y_range, ax.get_ylim())
        )
        views[index] = replace(views[index], x_range=xlim, y_range=ylim)
    return session.refresh_frame(
        scene_id=bridge.scene.id,
        expected_revision=session.scene_revision(bridge.scene.id),
        source_generation=0,
        views2d=tuple(views),
        reason=FrameReason.NAVIGATION,
    )


def qualify(backend: str, output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    figure = make_figure()
    canvas = figure.canvas
    initial = source_limits(figure)
    moved = [((2.0, 8.0), (-1.3, 1.7)), ((1.0, 7.0), (0.5, 5.0))]
    steps = []
    with gsp.open_session(backend=backend) as session:
        with bridge_figure(figure, ownership="live") as bridge:
            assert [row["route"] for row in bridge.route_report] == ["gpu", "gpu"], (
                bridge.route_report
            )
            result = bridge.render(session)
            steps.append(check("initial", result, backend, output, initial, (800, 600), DPI))

            receipt = navigate(bridge, session, figure, moved)
            assert receipt is not None, "navigation was cancelled"
            np.testing.assert_allclose(source_limits(figure), moved)
            steps.append(check("navigation", result, backend, output, moved, (800, 600), DPI))

            receipt = bridge.resize(session, 733, 437, device_scale=1.25)
            assert receipt is not None, "resize was cancelled"
            np.testing.assert_allclose(source_limits(figure), moved)
            np.testing.assert_allclose(figure.get_size_inches() * DPI, (733, 437))
            assert figure.dpi == DPI and figure.canvas is canvas
            steps.append(
                check("resize_odd_1.25", result, backend, output, moved, (916, 546), 1.25 * DPI)
            )
            report = {
                "backend": backend,
                "ownership": bridge.ownership,
                "accepted_revision": receipt.revision,
                "presentation": "not verified; offscreen readback of accepted frames",
                "route_report": bridge.route_report,
                "startup_report": bridge.startup_report,
                "steps": steps,
            }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run(backend: str, frames: int = 0) -> None:
    """Host the live figure; a positive frame count gives a bounded GUI smoke run."""
    figure = make_figure()
    with gsp.open_session(backend=backend) as session:
        with bridge_figure(figure, ownership="live") as bridge:
            result = bridge.display(session, block=False)
            print(
                f"Hosting the Matplotlib figure with {backend}. "
                "Pan or zoom either plot, resize the window, then close it.",
                flush=True,
            )
            if not frames:
                session.run()
            elif backend == "datoviz":
                result.show(frame_count=frames)
            else:
                import matplotlib.pyplot as plt

                result.figure.canvas.draw()
                plt.pause(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"), default="matplotlib")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="run the offscreen checks into this directory")
    mode.add_argument("--frames", type=int, help="close the hosted window after a bounded run")
    args = parser.parse_args()
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
    if args.output is not None:
        print(json.dumps(qualify(args.backend, args.output), indent=2))
    else:
        run(args.backend, args.frames or 0)


if __name__ == "__main__":
    main()
