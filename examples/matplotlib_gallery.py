"""Independent gallery adaptations for the native pyplot backend.

See docs/matplotlib-gallery.md for upstream themes, deliberate differences and
unsupported features. These are maintained examples, not unmodified upstream scripts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

CASES = (
    "steps",
    "gaps",
    "stacked",
    "grid",
    "images",
    "scatter",
    "bars",
    "histograms",
    "errorbars",
    "segments",
    "markers",
    "line-markers",
    "bar-outlines",
    "step-histograms",
    "pcolormesh",
    "pcolormesh-norms",
    "fill-between",
    "stackplot",
    "contours",
    "contour-overlays",
    "colorbars",
    "colorbar-ranges",
    "triplot-steps",
    "categorical",
    "image-overlays",
    "image-contours",
    "eventplot",
    "multicolored-lines",
    "filled-stairs",
    "stepfilled-histograms",
    "axis-visibility",
    "axis-grids-spines",
    "subplot-mosaic",
    "gridspec-spans",
    "tripcolor",
    "tricontour",
)


def make_figure(plt: Any, *, case: str = "steps") -> Any:
    if case not in CASES:
        raise ValueError(f"unknown gallery case: {case}")
    if case in ("subplot-mosaic", "gridspec-spans"):
        return _spanning_figure(plt, case)
    shape = (3, 1) if case in ("steps", "stacked") else (2, 2)
    figure, axes = plt.subplots(*shape, figsize=(10, 8), dpi=100, squeeze=False)
    x = np.linspace(0, 10, 121)
    for index, ax in enumerate(axes.flat):
        finish = None  # Optional per-panel guide override after the shared defaults.
        if case == "steps":
            where = ("pre", "post", "mid")[index]
            sx = np.arange(10)
            sy = np.sin(sx * 0.6)
            ax.step(sx, sy, where=where, color="#2878c8", linewidth=2)
            ax.scatter(sx, sy, s=22, color="#d45436", edgecolors="none")
            title = f"Step placement: {where}"
        elif case == "gaps":
            y = np.sin(x)
            if index == 0:
                ax.plot(x, y, color="#2878c8")
                title = "Complete signal"
            elif index == 1:
                keep = (x < 3) | (x > 5)
                ax.plot(x[keep], y[keep], color="#2878c8")
                title = "Removed samples: connected"
            else:
                mask = (x >= 3) & (x <= 5)
                values = np.ma.masked_where(mask, y) if index == 2 else np.where(mask, np.nan, y)
                ax.plot(x, values, color="#2878c8")
                title = "Masked gap" if index == 2 else "NaN gap"
        elif case in ("stacked", "grid"):
            y = np.sin(x * (index + 1)) * np.exp(-x / 8)
            ax.plot(x, y, color="#2878c8", linewidth=2)
            ax.plot(x, -y * 0.6, color="#d45436", linewidth=1)
            title = f"Channel {index + 1}"
            if case == "grid" and index == 3:
                ax.invert_xaxis()
                title += " (inverted X)"
        elif case == "images":
            row, col = np.mgrid[0:32, 0:40]
            image = np.sin(col / 5 + index) * np.cos(row / 4)
            ax.imshow(
                image,
                extent=(0, 10, -2, 2),
                origin="lower" if index % 2 else "upper",
                interpolation="nearest",
                aspect="auto",
                cmap=("viridis", "plasma", "gray", "coolwarm")[index],
                vmin=-1,
                vmax=1,
            )
            title = f"Nearest image {index + 1}"
        elif case == "bars":
            groups = np.arange(5)
            first = np.array([3.0, -1.5, 2.2, 4.1, -0.6])
            second = np.array([1.2, 2.5, -2.0, 1.8, 3.1])
            if index == 0:
                ax.bar(groups - 0.2, first, width=0.4, color="#2878c8", edgecolor="none")
                ax.bar(groups + 0.2, second, width=0.4, color="#d45436", edgecolor="none")
                title = "Grouped bars, signed heights"
            elif index == 1:
                ax.bar(groups, np.abs(first), color="#2878c8", edgecolor="none")
                ax.bar(groups, np.abs(second), bottom=np.abs(first), color="#e0a030")
                title = "Stacked bars (explicit bottom)"
            elif index == 2:
                ax.barh(groups, first, height=0.6, left=0.5, color="#3a9a5a", edgecolor="none")
                title = "Horizontal bars, left=0.5"
            else:
                ax.bar(groups, first, width=-0.6, align="edge", color="#8050b0", edgecolor="none")
                title = "Edge-aligned negative width"
        elif case == "histograms":
            rng = np.random.default_rng(7 + index)
            samples = rng.normal(index - 1.5, 1 + 0.2 * index, 2000)
            if index == 0:
                ax.hist(samples, bins=30, color="#2878c8")
                title = "Histogram, 30 bins"
            elif index == 1:
                ax.hist(samples, bins=np.linspace(-6, 4, 21), density=True, color="#d45436")
                title = "Density, explicit edges"
            elif index == 2:
                ax.hist(samples, bins=25, orientation="horizontal", color="#3a9a5a")
                title = "Horizontal histogram"
            else:
                other = rng.normal(1, 0.6, 1500)
                ax.hist([samples, other], bins=20, stacked=True, color=["#8050b0", "#e0a030"])
                title = "Stacked histograms"
        elif case == "errorbars":
            ex = np.arange(1, 9, dtype=float)
            ey = np.sin(ex * 0.7) + 0.2 * index
            low, high = 0.1 + 0.05 * ex, 0.3 + 0.03 * ex[::-1]
            if index == 0:
                ax.errorbar(ex, ey, yerr=[low, high], fmt="none", ecolor="#2878c8", elinewidth=1.5)
                ax.scatter(ex, ey, s=25, color="#2878c8", edgecolors="none")
                title = "Asymmetric Y errors (no caps)"
            elif index == 1:
                ax.errorbar(ex, ey, xerr=[low, high], yerr=0.25, fmt="none", ecolor="#d45436")
                ax.scatter(ex, ey, s=25, color="#d45436", edgecolors="none")
                title = "Asymmetric X and symmetric Y errors"
            elif index == 2:
                ax.errorbar(ex, ey, yerr=[low, high], color="#3a9a5a", linewidth=2)
                title = "Error bars with a connecting line"
            else:
                values = np.array([0.4, -0.8, 1.6, -2.2, 0.9, 2.8, -1.1, 0.2])
                ax.errorbar(ex, values, yerr=[high * 2, low * 2], fmt="none", ecolor="#8050b0")
                ax.scatter(ex, values, s=25, color="#8050b0", edgecolors="none")
                title = "Signed values, large lower errors"
        elif case == "segments":
            sx = np.arange(8, dtype=float)
            if index == 0:
                ax.hlines(
                    sx * 0.5,
                    sx * 0.3,
                    sx * 0.3 + 3,
                    colors=["#2878c8", "#d45436", "#3a9a5a", "#8050b0"],
                    linewidths=[1, 2, 3, 4],
                )
                title = "hlines: cycled colors and widths"
            elif index == 1:
                values = np.cos(sx * 0.8) * 2
                ax.vlines(sx, 0, values, colors="#2878c8", linewidths=3)
                ax.hlines(0, -0.5, 7.5, colors="#202020", linewidths=1)
                title = "vlines from a zero baseline"
            elif index == 2:
                from matplotlib.collections import LineCollection

                rng = np.random.default_rng(3)
                starts = rng.uniform(0, 8, (12, 2))
                ends = starts + rng.normal(0, 1.2, (12, 2))
                ax.add_collection(
                    LineCollection(
                        np.stack([starts, ends], axis=1),
                        colors=[("#d45436" if i % 2 else "#2878c8") for i in range(12)],
                        linewidths=np.linspace(1, 5, 12),
                    )
                )
                ax.set(xlim=(-2, 10), ylim=(-2, 10))
                title = "Direct LineCollection, 12 segments"
            else:
                ax.vlines([1, 3, 5, 7], [-2, -1, 0, 1], [2, 3, -1, 4], colors="#3a9a5a")
                ax.hlines([-1.5, 3.5], [0, 2], [8, 6], colors=["#8050b0", "#e0a030"])
                title = "Mixed vlines/hlines extents"
        elif case == "markers":
            # Scatter edges default to round joins; linewidths=0 keeps shapes exact.
            rng = np.random.default_rng(7 + index)
            mx, my = rng.uniform(0, 10, 24), rng.uniform(-1, 1, 24)
            if index == 0:
                ax.scatter(
                    mx, my, s=rng.uniform(30, 160, 24), marker="s", color="#2878c8", linewidths=0
                )
                title = "Squares, varied sizes"
            elif index == 1:
                ax.scatter(mx, my, s=90, marker="D", color="#d45436", linewidths=0)
                title = "Diamonds"
            elif index == 2:
                ax.scatter(mx[:12], my[:12], s=110, marker="^", color="#3a9a5a", linewidths=0)
                ax.scatter(mx[12:], my[12:], s=110, marker="v", color="#8050b0", linewidths=0)
                title = "Up and down triangles"
            else:
                ax.scatter(mx[:8], my[:8], s=110, marker="<", color="#e0a030", linewidths=0)
                ax.scatter(mx[8:16], my[8:16], s=110, marker=">", color="#2878c8", linewidths=0)
                ax.scatter(mx[16:], my[16:], s=60, color="#202020", edgecolors="none")
                title = "Left/right triangles over discs"
        elif case == "line-markers":
            lx = np.arange(10, dtype=float)
            if index == 0:
                ax.plot(lx, np.sin(lx * 0.6), "o-", color="#2878c8")
                ax.plot(lx, np.cos(lx * 0.6), "s-", color="#d45436")
                title = "Disc and square markers on lines"
            elif index == 1:
                ax.plot(lx, np.sin(lx * 0.4) * 2, "D-", color="#3a9a5a", markersize=7)
                title = "Diamond markers, default edge"
            elif index == 2:
                # Stroked triangles grow about their incentre; edge width 0 keeps them exact.
                ax.plot(lx, lx * 0.2, "^", color="#8050b0", markersize=9, markeredgewidth=0)
                ax.plot(lx, 2 - lx * 0.2, "v", color="#e0a030", markersize=9, markeredgewidth=0)
                title = "Marker-only triangles"
            else:
                gy = np.sin(lx * 0.7)
                gy[[3, 7]] = np.nan
                ax.plot(lx, gy, "s-", color="#2878c8", markersize=7, linewidth=2)
                title = "NaN gaps keep finite markers"
        elif case == "bar-outlines":
            bx = np.arange(6, dtype=float)
            if index == 0:
                ax.bar(
                    bx,
                    [3, -1.5, 2, 4, -2.5, 1],
                    color="#2878c8",
                    edgecolor="#202020",
                    linewidth=1.5,
                )
                title = "Signed bars with black edges"
            elif index == 1:
                ax.barh(
                    bx,
                    [2, 3, 1.5, 4, 2.5, 3.5],
                    left=[0, -1, 0.5, -0.5, 0, 1],
                    fill=False,
                    edgecolor="#d45436",
                    linewidth=2,
                )
                title = "Unfilled horizontal bars, left offsets"
            elif index == 2:
                rng = np.random.default_rng(11)
                ax.hist(
                    rng.normal(0, 1, 800), bins=20, color="#3a9a5a", edgecolor="white", linewidth=1
                )
                title = "Histogram with white bin edges"
            else:
                low, high = np.array([1, 2, 1.5, 3]), np.array([2, 1, 2.5, 1])
                ax.bar(bx[:4], low, width=0.9, color="#8050b0", edgecolor="#202020")
                ax.bar(bx[:4], high, width=0.9, bottom=low, color="#e0a030", edgecolor="#202020")
                title = "Stacked bars; each edge after its fill"
        elif case == "step-histograms":
            rng = np.random.default_rng(5 + index)
            if index == 0:
                ax.hist(
                    rng.normal(0, 1, 1000), bins=25, histtype="step", color="#2878c8", linewidth=2
                )
                title = "Step histogram"
            elif index == 1:
                for offset, color in ((-1, "#d45436"), (0.5, "#3a9a5a"), (2, "#8050b0")):
                    ax.hist(
                        rng.normal(offset, 0.8, 600),
                        bins=np.linspace(-4, 5, 31),
                        histtype="step",
                        color=color,
                    )
                title = "Overlaid step histograms"
            elif index == 2:
                values = np.abs(np.sin(np.arange(12) * 0.6)) * 3 + 0.5
                values[[4, 9]] = np.nan
                ax.stairs(values, np.arange(13), baseline=None, color="#e0a030", linewidth=2)
                ax.stairs(values * 0.5, np.arange(13), color="#202020")
                title = "stairs: NaN gaps, with and without baseline"
            else:
                ax.stairs(
                    rng.uniform(1, 4, 8),
                    np.linspace(0, 8, 9) ** 1.2,
                    orientation="horizontal",
                    color="#2878c8",
                    linewidth=1.5,
                )
                ax.hist(
                    [rng.normal(3, 1, 300), rng.normal(5, 1, 300)],
                    bins=12,
                    histtype="step",
                    stacked=True,
                    orientation="horizontal",
                    color=["#d45436", "#3a9a5a"],
                )
                title = "Horizontal stairs and stacked steps"
        elif case == "pcolormesh":
            gx, gy = np.meshgrid(np.linspace(-3, 3, 25), np.linspace(-2, 2, 17))
            field = np.sin(gx) * np.cos(gy * 1.5) + 0.1 * gx
            if index == 0:
                ax.pcolormesh(
                    np.linspace(-3, 3, 26),
                    np.linspace(-2, 2, 18),
                    field,
                    cmap="viridis",
                    vmin=-1.3,
                    vmax=1.3,
                )
                title = "Uniform cells, explicit limits"
            elif index == 1:
                ex, ey = np.geomspace(1, 50, 26), np.r_[0, np.cumsum(np.linspace(0.2, 1, 17))]
                ax.pcolormesh(ex, ey, field, cmap="plasma", vmin=-1.3, vmax=1.3)
                title = "Nonuniform cell edges"
            elif index == 2:
                masked = np.ma.masked_where(np.hypot(gx, gy) < 1.2, field)
                ax.pcolormesh(
                    np.linspace(-3, 3, 26),
                    np.linspace(-2, 2, 18),
                    masked,
                    cmap="cividis",
                    vmin=-1.3,
                    vmax=1.3,
                )
                title = "Masked cells stay empty"
            else:
                ax.pcolormesh(
                    np.arange(12),
                    np.arange(8),
                    np.add.outer(np.arange(8), np.arange(12)) % 5,
                    cmap="magma",
                    shading="nearest",
                    vmin=0,
                    vmax=4,
                )
                ax.invert_yaxis()
                title = "Nearest shading, inverted Y"
        elif case == "pcolormesh-norms":
            from matplotlib import colormaps
            from matplotlib.colors import BoundaryNorm, LogNorm, TwoSlopeNorm

            gx, gy = np.meshgrid(np.linspace(0, 4, 21), np.linspace(0, 3, 16))
            edges_x, edges_y = np.linspace(0, 4, 22), np.linspace(0, 3, 17)
            if index == 0:
                ax.pcolormesh(
                    edges_x, edges_y, np.exp(gx + gy - 3), cmap="viridis", norm=LogNorm(1e-2, 50)
                )
                title = "LogNorm colours (linear axes)"
            elif index == 1:
                ax.pcolormesh(
                    edges_x,
                    edges_y,
                    gx - 1.2 * gy + 0.5,
                    cmap="RdBu_r",
                    norm=TwoSlopeNorm(0, -4, 2),
                )
                title = "TwoSlopeNorm around zero"
            elif index == 2:
                levels = [-1, -0.5, 0, 0.25, 0.5, 1]
                ax.pcolormesh(
                    edges_x,
                    edges_y,
                    np.sin(gx) * np.cos(gy),
                    cmap="viridis",
                    norm=BoundaryNorm(levels, 256),
                )
                title = "BoundaryNorm, discrete bins"
            else:
                cmap = colormaps["viridis"].with_extremes(
                    under="#202020", over="#e0e0e0", bad="#d45436"
                )
                values = np.ma.masked_where((gx > 1.8) & (gx < 2.4), np.sin(gx * 1.5) * gy)
                ax.pcolormesh(edges_x, edges_y, values, cmap=cmap, vmin=-1.5, vmax=1.5)
                title = "Under, over and opaque bad colours"
        elif case == "fill-between":
            # facecolor= only: color= also strokes the polygon edge, which is refused.
            fx = np.linspace(0, 4 * np.pi, 80)
            if index == 0:
                ax.fill_between(fx, np.sin(fx), 0.6 * np.cos(1.3 * fx), facecolor="#2878c8")
                ax.plot(fx, np.sin(fx), color="#202020", linewidth=1)
                title = "Crossing curves (both lobes filled)"
            elif index == 1:
                upper, lower = np.sin(fx), np.sin(fx - 0.8) * 0.8
                ax.fill_between(
                    fx, upper, lower, where=upper > lower, interpolate=True, facecolor="#3a9a5a"
                )
                ax.fill_between(
                    fx, upper, lower, where=upper <= lower, interpolate=True, facecolor="#d45436"
                )
                title = "where= with interpolated crossings"
            elif index == 2:
                gy = np.sin(fx) + 1.2
                gy[20:26] = np.nan
                ax.fill_between(fx, gy, 0, step="mid", facecolor="#8050b0")
                title = "Step fill with a NaN gap"
            else:
                fy = np.linspace(0, 6, 50)
                ax.fill_betweenx(fy, np.sin(fy) - 1.5, np.cos(fy * 0.7) + 1, facecolor="#e0a030")
                title = "fill_betweenx"
        elif case == "stackplot":
            sx_ = np.linspace(0, 10, 60)
            layers = [np.abs(np.sin(sx_ * k * 0.3 + k)) + 0.2 for k in range(1, 5)]
            colors = ["#2878c8", "#d45436", "#3a9a5a", "#e0a030"]
            if index == 0:
                ax.stackplot(sx_, layers, colors=colors)
                title = "Stacked areas"
            elif index == 1:
                ax.stackplot(sx_, layers, colors=colors, baseline="sym")
                title = "Symmetric baseline (ThemeRiver)"
            elif index == 2:
                ax.stackplot(sx_, layers, colors=colors, baseline="wiggle")
                title = "Wiggle baseline"
            else:
                ax.fill_between(sx_, np.sin(sx_) * 2, -1, facecolor="#8050b0", zorder=1)
                ax.fill_between(sx_, np.cos(sx_) * 1.5, -2, facecolor="#e0a030", zorder=2)
                ax.plot(sx_, np.sin(sx_) * 2, color="#202020", zorder=3)
                title = "Overlapping bands in z-order"
        elif case == "contours":
            cx = np.linspace(-3, 3, 60)
            CX, CY = np.meshgrid(cx, cx)
            # A peak and a trough: closed loops inside, open runs to the edges.
            field = (
                np.exp(-(CX**2) - CY**2) - np.exp(-((CX - 1.2) ** 2) - (CY - 1) ** 2) + 0.15 * CX
            )
            if index == 0:
                ax.contour(CX, CY, field, levels=10, cmap="viridis", linewidths=1.5)
                title = "Colour-mapped levels"
            elif index == 1:
                ax.contour(
                    CX,
                    CY,
                    field,
                    levels=[-0.6, -0.3, 0.0, 0.3, 0.6],
                    colors=["#2878c8", "#3a9a5a", "#202020", "#e0a030", "#d45436"],
                    linewidths=[1, 2, 3, 2, 1],
                )
                title = "Explicit colours and widths per level"
            elif index == 2:
                nx = np.geomspace(1, 10, 40)
                ax.contour(nx, cx, np.sin(nx[None, :] * 0.8) * np.cos(cx[:, None]), levels=6)
                title = "Nonuniform grid"
            else:
                ax.contour(CX, CY, field, levels=8, colors="#202020", negative_linestyles="solid")
                ax.invert_yaxis()
                title = "Monochrome, inverted Y"
        elif case == "contour-overlays":
            cx = np.linspace(-3, 3, 50)
            CX, CY = np.meshgrid(cx, cx)
            field = np.sin(CX * 1.3) * np.cos(CY * 1.1)
            if index == 0:
                ax.pcolormesh(cx, cx, field[:-1, :-1], cmap="RdBu_r", vmin=-1, vmax=1)
                ax.contour(CX, CY, field, levels=6, colors="#202020", negative_linestyles="solid")
                title = "Contours over a pcolormesh"
            elif index == 1:
                ax.pcolormesh(cx, cx, field[:-1, :-1], cmap="gray", vmin=-1.5, vmax=1.5)
                ax.contour(CX, CY, field, levels=6, cmap="plasma", linewidths=2)
                title = "Colour-mapped contours over a grey mesh"
            elif index == 2:
                ax.contour(CX, CY, field, levels=[-0.5, 0.5], cmap="coolwarm", linewidths=3)
                title = "Wide closed loops (round closures)"
            else:
                ax.contour(CX, CY, field, levels=5, cmap="viridis", zorder=1)
                ax.plot(cx, np.sin(cx), color="#d45436", linewidth=2, zorder=3)
                title = "Contours under a line"
        elif case == "colorbars":
            rng = np.random.default_rng(7 + index)
            if index == 0:
                px, py = rng.uniform(0, 10, (2, 120))
                points = ax.scatter(px, py, c=py * 40, s=36, cmap="plasma", vmin=0, vmax=400)
                figure.colorbar(points, ax=ax, label="Depth (m)")
                title = "Scatter with fixed limits"
            elif index == 1:
                px = rng.uniform(0, 10, 150)
                py = np.sin(px) + rng.normal(0, 0.2, 150)
                points = ax.scatter(px, py, c=np.abs(py), s=20, cmap="viridis")
                figure.colorbar(points, ax=ax, label="|value|")
                title = "Scatter with autoscaled limits"
            elif index == 2:
                gx, gy = np.meshgrid(np.linspace(-3, 3, 48), np.linspace(-2, 2, 32))
                field = np.sin(gx * 1.4) * np.cos(gy * 1.8) * 1.4  # Exceeds the limits.
                image = ax.imshow(
                    field,
                    extent=(-3, 3, -2, 2),
                    origin="lower",
                    interpolation="nearest",
                    aspect="auto",
                    cmap="viridis",
                    vmin=-1,
                    vmax=1,
                )
                figure.colorbar(image, ax=ax, label="Amplitude (mV)")
                title = "Image clipped to its limits"
            else:
                image = ax.imshow(
                    rng.normal(0, 1, (24, 36)).cumsum(axis=1),
                    interpolation="nearest",
                    aspect="auto",
                    cmap="gray",
                )
                figure.colorbar(image, ax=ax)
                title = "Grey image, upper origin"
        elif case == "colorbar-ranges":
            rng = np.random.default_rng(11 + index)
            if index == 0:
                px, py = rng.normal(0, 1, (2, 200))
                points = ax.scatter(px, py, c=px - py, s=24, cmap="cividis", vmin=-3, vmax=1)
                figure.colorbar(points, ax=ax, label="Difference")
                title = "Asymmetric negative range"
            elif index == 1:
                gx, gy = np.meshgrid(np.linspace(0, 1, 40), np.linspace(0, 1, 30))
                image = ax.imshow(
                    1000 + 4000 * gx * gy,
                    extent=(0, 1, 0, 1),
                    origin="lower",
                    interpolation="nearest",
                    aspect="auto",
                    cmap="inferno",
                )
                figure.colorbar(image, ax=ax, label="Counts")
                title = "Large values"
            elif index == 2:
                gx, gy = np.meshgrid(np.linspace(-1, 1, 30), np.linspace(-1, 1, 30))
                image = ax.imshow(
                    gx**2 + gy**2,
                    extent=(-1, 1, -1, 1),
                    origin="lower",
                    interpolation="nearest",
                    aspect="auto",
                    cmap="magma",
                    vmin=0,
                    vmax=2,
                )
                figure.colorbar(image, ax=ax, ticks=[0, 0.25, 1, 2], label="Radius²")
                title = "Explicit colorbar ticks"
            else:
                px = rng.uniform(0, 10, 80)
                points = ax.scatter(px, np.cos(px), c=px, s=40, cmap="gray", vmin=0, vmax=10)
                figure.colorbar(points, ax=ax, label="Position")
                title = "Grey points"
        elif case == "triplot-steps":
            import matplotlib.tri as mtri

            rng = np.random.default_rng(21 + index)
            if index == 0:
                angles = np.linspace(0, 2 * np.pi, 9, endpoint=False)
                tx = np.concatenate([np.cos(angles) * r for r in (0.4, 0.8, 1.2)])
                ty = np.concatenate([np.sin(angles + r) * r for r in (0.4, 0.8, 1.2)])
                ax.triplot(mtri.Triangulation(tx, ty), color="#2878c8", linewidth=1)
                title = "triplot (Delaunay edges)"
            elif index == 1:
                tx, ty = rng.uniform(0, 10, (2, 30))
                ax.triplot(mtri.Triangulation(tx, ty), "o-", color="#3a9a5a", markersize=4)
                title = "triplot with node markers"
            elif index == 2:
                sx = np.arange(12)
                ax.plot(sx, np.sin(sx * 0.5), drawstyle="steps", color="#d45436", linewidth=2)
                title = 'drawstyle="steps" (steps-pre)'
            else:
                sx = np.arange(12)
                ax.plot(sx, np.cos(sx * 0.5), drawstyle="steps", color="#8050b0", linewidth=2)
                ax.plot(sx, np.cos(sx * 0.5), linestyle="none", color="#202020")  # Paints nothing.
                title = "Steps beside an invisible line"
        elif case == "categorical":
            if index == 0:
                ax.bar(["apple", "banana", "cherry", "date"], [3, 5, 2, 4], color="#e0a030")
                title = "Bars over string categories"
            elif index == 1:
                ax.barh(["north", "east", "south", "west"], [7, 3, 5, 6], color="#2878c8")
                title = "Horizontal bars over categories"
            elif index == 2:
                months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
                ax.plot(months, [2.1, 2.8, 4.0, 3.2, 5.1, 4.4], color="#d45436", marker="o")
                title = "Line over categorical X"
            else:
                ax.scatter(
                    [1, 4, 2, 5, 3], ["low", "high", "mid", "high", "low"], s=60, color="#3a9a5a"
                )
                title = "Scatter over categorical Y"
        elif case == "image-overlays":
            ix, iy = np.meshgrid(np.linspace(0, 4, 40), np.linspace(0, 3, 30))
            field = np.sin(ix * 1.5) * np.cos(iy * 2)
            image_kw = {
                "extent": (0, 4, 0, 3),
                "origin": "lower",
                "interpolation": "nearest",
                "aspect": "auto",
            }
            if index == 0:
                ax.imshow(field, cmap="gray", **image_kw)
                ax.plot(ix[0], 1.5 + np.sin(ix[0] * 2), color="#d45436", linewidth=2.5)
                title = "Line over an image"
            elif index == 1:
                ax.imshow(field, cmap="viridis", **image_kw)
                rng = np.random.default_rng(5)
                ax.scatter(*rng.uniform([0, 0], [4, 3], (40, 2)).T, s=30, color="#e0a030")
                title = "Scatter over an image"
            elif index == 2:
                ax.bar([1, 2, 3], [2.5, 1.5, 2], width=0.5, color="#3a9a5a", zorder=1)
                ax.imshow(
                    field, cmap="gray", zorder=1.5, **(image_kw | {"extent": (1.6, 3.6, 0.5, 2.0)})
                )
                ax.plot([0, 4], [0.3, 2.8], color="#d45436", linewidth=2, zorder=2)
                ax.set(xlim=(0, 4), ylim=(0, 3))
                title = "Image between bars and a line"
            else:
                ax.plot([0, 4], [0, 3], color="#2878c8", linewidth=6, zorder=1)
                ax.imshow(
                    field, cmap="magma", zorder=3, **(image_kw | {"extent": (1, 3, 0.5, 2.5)})
                )
                ax.set(xlim=(0, 4), ylim=(0, 3))
                title = "Image above a line"
        elif case == "image-contours":
            cx = np.linspace(-3, 3, 60)
            field = np.exp(-(cx[None, :] ** 2) - cx[:, None] ** 2) - np.exp(
                -((cx[None, :] - 1.2) ** 2) - (cx[:, None] - 1) ** 2
            )
            image_kw = {
                "extent": (-3, 3, -3, 3),
                "origin": "lower",
                "interpolation": "nearest",
                "aspect": "auto",
            }
            if index == 0:
                image = ax.imshow(field, cmap="viridis", vmin=-1, vmax=1, **image_kw)
                ax.contour(cx, cx, field, levels=6, colors="white", negative_linestyles="solid")
                figure.colorbar(image, ax=ax, label="Field")
                title = "Image, contours and colorbar"
            elif index == 1:
                ax.imshow(field, cmap="gray", **image_kw)
                ax.contour(cx, cx, field, levels=8, cmap="plasma", linewidths=1.5)
                figure.colorbar(ax.images[0], ax=ax)
                title = "Grey image under coloured contours"
            elif index == 2:
                image = ax.imshow(field, cmap="cividis", vmin=-1, vmax=1, **image_kw)
                ax.plot(cx, np.sin(cx * 1.5) * 2, color="#d45436", linewidth=2)
                figure.colorbar(image, ax=ax, label="Field")
                title = "Image with a line and colorbar"
            else:
                image = ax.imshow(field, cmap="inferno", vmin=-1, vmax=1, **image_kw)
                ax.contour(
                    cx,
                    cx,
                    field,
                    levels=[-0.5, 0, 0.5],
                    colors="#30c0f0",
                    linewidths=2.5,
                    negative_linestyles="solid",
                )
                figure.colorbar(image, ax=ax)
                title = "Selected levels over an image"
        elif case == "eventplot":
            rng = np.random.default_rng(31 + index)
            if index == 0:
                ax.eventplot(rng.uniform(0, 10, (6, 25)), colors="#2878c8", linelengths=0.7)
                title = "eventplot rows"
            elif index == 1:
                ax.eventplot(
                    [rng.uniform(0, 10, n) for n in (12, 30, 8)],
                    colors=["#d45436", "#3a9a5a", "#8050b0"],
                    lineoffsets=[1, 3, 5],
                    linelengths=[1.6, 0.8, 1.2],
                    linewidths=[1, 2, 3],
                )
                title = "Per-row offsets, lengths and widths"
            elif index == 2:
                ax.eventplot(rng.normal(0, 1, (4, 40)), orientation="vertical", colors="#e0a030")
                title = "Vertical eventplot"
            else:
                spikes = np.sort(rng.uniform(0, 10, 50))
                ax.plot(spikes, np.sin(spikes) * 0.4 + 2, color="#202020", linewidth=1)
                ax.eventplot(spikes, colors="#2878c8", lineoffsets=0.5, linelengths=0.6)
                title = "Events under a line"
        elif case == "multicolored-lines":
            from matplotlib.collections import LineCollection

            mx = np.linspace(0, 3 * np.pi, 160)
            if index < 3:
                my = np.sin(mx + index) * (1 + 0.2 * index)
                points = np.c_[mx, my]
                pieces = np.stack([points[:-1], points[1:]], axis=1)
                values = (np.cos(mx[:-1]), my[:-1], np.linspace(0, 1, len(pieces)))[index]
                collection = LineCollection(
                    pieces,
                    array=values,
                    cmap=("viridis", "coolwarm", "plasma")[index],
                    linewidths=(2, 3, np.linspace(0.5, 5, len(pieces)))[index],
                )
                collection.set_clim(values.min(), values.max())
                ax.add_collection(collection)
                ax.set(xlim=(0, mx[-1]), ylim=(-1.8, 1.8))
                title = (
                    "Coloured by derivative",
                    "Coloured by value",
                    "Coloured by position, varying width",
                )[index]
            else:
                rng = np.random.default_rng(8)
                walks = np.cumsum(rng.normal(0, 1, (6, 50)), axis=1)
                collection = LineCollection(
                    [np.c_[np.arange(50), w] for w in walks],
                    array=walks[:, -1],
                    cmap="cividis",
                    linewidths=2,
                )
                collection.set_clim(walks[:, -1].min(), walks[:, -1].max())
                ax.add_collection(collection)
                ax.autoscale_view()
                title = "Paths coloured by final value"
        elif case == "filled-stairs":
            rng = np.random.default_rng(51 + index)
            edges = np.linspace(0, 10, 13)
            values = rng.uniform(1, 5, 12)
            if index == 0:
                values[5] = np.nan
                ax.stairs(values, edges, fill=True, color="#2878c8")
                title = "Filled stairs with a NaN gap"
            elif index == 1:
                lower = rng.uniform(0.5, 2, 12)
                ax.stairs(lower, edges, fill=True, color="#3a9a5a")
                ax.stairs(lower + values, edges, baseline=lower, fill=True, color="#e0a030")
                title = "Stacked stairs (per-bin baseline)"
            elif index == 2:
                ax.stairs(
                    values - 3,
                    edges,
                    baseline=0,
                    fill=True,
                    color="#d45436",
                    orientation="horizontal",
                )
                title = "Horizontal stairs crossing the baseline"
            else:
                ax.stairs(values, edges, baseline=0.5, fill=True, color="#b0c8e8")
                ax.stairs(values, edges, baseline=0.5, color="#203050", linewidth=2)
                ax.plot(edges, 3 + np.sin(edges), color="#d45436", linewidth=2)
                title = "Fill, outline and a line"
        elif case == "stepfilled-histograms":
            rng = np.random.default_rng(61 + index)
            bins = np.linspace(-4, 4, 25)
            if index == 0:
                ax.hist(rng.normal(0, 1, 800), bins=bins, histtype="stepfilled", color="#8050b0")
                title = 'histtype="stepfilled"'
            elif index == 1:
                ax.hist(
                    [rng.normal(m, 0.8, 400) for m in (-1, 0, 1.2)],
                    bins=bins,
                    histtype="stepfilled",
                    stacked=True,
                    color=["#2878c8", "#3a9a5a", "#e0a030"],
                )
                title = "Stacked stepfilled"
            elif index == 2:
                ax.hist(
                    rng.normal(0.5, 1.2, 600),
                    bins=bins,
                    histtype="stepfilled",
                    orientation="horizontal",
                    color="#d45436",
                )
                title = "Horizontal stepfilled"
            else:
                data = rng.normal(0, 1, 500)
                ax.hist(data, bins=bins, histtype="stepfilled", color="#c8d8e8")
                ax.hist(data, bins=bins, histtype="step", color="#203050", linewidth=1.5)
                title = "Stepfilled under its step outline"
        elif case == "axis-visibility":
            rng = np.random.default_rng(71 + index)
            if index == 0:
                gx, gy = np.meshgrid(np.linspace(-2, 2, 48), np.linspace(-2, 2, 36))
                ax.imshow(
                    np.exp(-(gx**2) - gy**2) * np.cos(3 * gx),
                    cmap="viridis",
                    extent=(-2, 2, -2, 2),
                    origin="lower",
                    interpolation="nearest",
                    aspect="auto",
                )
                title = 'imshow with axis("off")'
                finish = lambda a: a.axis("off")  # noqa: E731
            elif index == 1:
                ax.scatter(*rng.normal(0, 1, (2, 120)), s=25, color="#2878c8")
                title = 'Scatter with axis("off")'
                finish = lambda a: a.axis("off")  # noqa: E731
            elif index == 2:
                ax.plot(x, np.sin(x), color="#d45436", linewidth=2)
                title = "No X ticks, unlabelled X"
                finish = lambda a: (a.set_xticks([]), a.set_xlabel(""))  # noqa: E731
            else:
                ax.bar(np.arange(6), rng.uniform(1, 5, 6), color="#3a9a5a")
                title = "No ticks on either axis"
                finish = lambda a: (  # noqa: E731
                    a.set_xticks([]),
                    a.set_yticks([]),
                    a.set(xlabel="", ylabel=""),
                )
        elif case == "axis-grids-spines":
            rng = np.random.default_rng(81 + index)
            if index == 0:
                ax.bar(np.arange(8), rng.uniform(1, 6, 8), color="#2878c8")
                title = 'grid(axis="y")'
                finish = lambda a: (a.grid(False), a.grid(True, axis="y"))  # noqa: E731
            elif index == 1:
                ax.barh(np.arange(6), rng.uniform(1, 6, 6), color="#e0a030")
                title = 'grid(axis="x")'
                finish = lambda a: (a.grid(False), a.grid(True, axis="x"))  # noqa: E731
            elif index == 2:
                ax.plot(x, np.cos(x) * np.exp(-x / 6), color="#8050b0", linewidth=2)
                title = "All spines hidden"
                finish = lambda a: (a.grid(False), a.spines[:].set_visible(False))  # noqa: E731
            else:
                ax.scatter(*rng.uniform(0, 10, (2, 60)), s=30, color="#d45436")
                title = "Y grid, left spine hidden"
                finish = lambda a: (  # noqa: E731
                    a.grid(False),
                    a.grid(True, axis="y"),
                    a.spines[["left", "top", "right"]].set_visible(False),
                )
        elif case in ("tripcolor", "tricontour"):
            import matplotlib.tri as mtri

            rng = np.random.default_rng(101 + index)
            if index == 2:  # Annulus with the central hole masked.
                radii, angles = np.meshgrid(
                    np.linspace(0.3, 1, 8), np.linspace(0, 2 * np.pi, 24, endpoint=False)
                )
                tx, ty = (radii * np.cos(angles)).ravel(), (radii * np.sin(angles)).ravel()
                tri = mtri.Triangulation(tx, ty)
                cx, cy = tx[tri.triangles].mean(1), ty[tri.triangles].mean(1)
                tri.set_mask(np.hypot(cx, cy) < 0.3)
            else:
                tx, ty = rng.uniform(-2, 2, (2, 70))
                tri = mtri.Triangulation(tx, ty)
            field = np.exp(-(tx**2) - ty**2) * np.cos(2 * tx) + 0.3 * ty
            if case == "tripcolor":
                if index == 0:
                    ax.tripcolor(tri, field[tri.triangles].mean(1), cmap="viridis")
                    title = "Flat values per triangle"
                elif index == 1:
                    ax.tripcolor(tri, field, cmap="magma")
                    title = "Point values (flat-averaged)"
                elif index == 2:
                    ax.tripcolor(tri, field, cmap="plasma")
                    title = "Masked annulus"
                else:
                    ax.tripcolor(tri, field, cmap="cividis")
                    ax.triplot(tri, color="#202020", linewidth=0.6)
                    title = "tripcolor under triplot edges"
            else:
                if index == 0:
                    ax.tricontour(tri, field, levels=8, cmap="viridis", linewidths=2)
                    title = "Colour-mapped tricontour"
                elif index == 1:
                    ax.tricontour(
                        tri, field, levels=6, colors="#2878c8", negative_linestyles="solid"
                    )
                    title = "Single-colour tricontour"
                elif index == 2:
                    ax.tripcolor(tri, field, cmap="gray")
                    ax.tricontour(
                        tri,
                        field,
                        levels=5,
                        colors="#e0a030",
                        linewidths=2,
                        negative_linestyles="solid",
                    )
                    title = "tricontour over tripcolor"
                else:
                    ax.triplot(tri, color="#b0b0b0", linewidth=0.6)
                    ax.tricontour(tri, field, levels=7, cmap="plasma", linewidths=1.5)
                    title = "tricontour over triplot"
        else:
            rng = np.random.default_rng(42 + index)
            sx = rng.uniform(0, 10, 160)
            sy = np.sin(sx) + rng.normal(0, 0.12, len(sx))
            ax.scatter(
                sx,
                sy,
                s=rng.uniform(8, 70, len(sx)),
                c=sy,
                cmap="viridis",
                edgecolors="none",
                vmin=-1.5,
                vmax=1.5,
            )
            title = f"Sized/color-mapped samples {index + 1}"
        ax.set(title=title, xlabel="Position", ylabel="Value")
        ax.grid(True)
        if finish is not None:
            finish(ax)
    figure.tight_layout()
    return figure


def _spanning_figure(plt: Any, case: str) -> Any:
    """Nonoverlapping spanning layouts: subplot_mosaic with an empty cell, GridSpec slices."""
    rng = np.random.default_rng(91)
    x = np.linspace(0, 10, 121)
    figure = plt.figure(figsize=(10, 8), dpi=100)
    if case == "subplot-mosaic":
        axd = figure.subplot_mosaic(
            [["line", "line", "bars"], ["scatter", ".", "bars"], ["steps", "steps", "steps"]]
        )
        axd["line"].plot(x, np.sin(x), color="#2878c8", linewidth=2)
        axd["bars"].barh(np.arange(6), rng.uniform(1, 5, 6), color="#e0a030")
        axd["scatter"].scatter(*rng.normal(0, 1, (2, 60)), s=20, color="#d45436")
        axd["steps"].stairs(
            rng.uniform(1, 4, 20), np.linspace(0, 10, 21), color="#3a9a5a", linewidth=2
        )
        titles = {
            "line": "Spans two columns",
            "bars": "Spans two rows",
            "scatter": "One cell (next to an empty cell)",
            "steps": "Spans the full width",
        }
        panels = [(axd[key], title) for key, title in titles.items()]
    else:
        grid = figure.add_gridspec(2, 3, width_ratios=[1, 2, 1])
        tall, wide = figure.add_subplot(grid[:, 0]), figure.add_subplot(grid[0, 1:])
        middle, corner = figure.add_subplot(grid[1, 1]), figure.add_subplot(grid[1, 2])
        tall.imshow(
            np.cos(np.linspace(0, 6, 40))[:, None] * np.ones((1, 12)),
            cmap="viridis",
            extent=(0, 1, 0, 10),
            origin="lower",
            interpolation="nearest",
            aspect="auto",
        )
        wide.plot(x, np.exp(-x / 4) * np.cos(2 * x), color="#8050b0", linewidth=2)
        middle.hist(rng.normal(0, 1, 400), bins=20, color="#2878c8")
        corner.scatter(*rng.uniform(0, 1, (2, 40)), s=25, color="#d45436")
        panels = [
            (tall, "Image over two rows"),
            (wide, "Line over two columns"),
            (middle, "Histogram, width ratio 2"),
            (corner, "Scatter, width ratio 1"),
        ]
    for ax, title in panels:
        ax.set(title=title, xlabel="Position", ylabel="Value")
        ax.grid(True)
    figure.tight_layout()
    return figure


def run(
    backend: str, *, case: str = "steps", output: Path | None = None, frames: int = 0
) -> tuple[str, ...]:
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend()
    else:
        import matplotlib

        matplotlib.use("Agg" if output else "QtAgg")
    import matplotlib.pyplot as plt

    figure = make_figure(plt, case=case)
    try:
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            if backend == "datoviz":
                figure.canvas.draw()
                output.write_bytes(figure.canvas.capture_png_bytes())
            else:
                figure.savefig(output)
        elif frames:
            plt.show(block=False)
            for _ in range(frames):
                figure.canvas.flush_events()
        else:
            plt.show()
        return (
            tuple(figure.canvas.diagnostics)
            if backend == "datoviz"
            else ("Ordinary Matplotlib reference; no GSP rendering.",)
        )
    finally:
        plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="steps")
    parser.add_argument("--backend", choices=("datoviz", "matplotlib"), default="datoviz")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--frames", type=int, default=0)
    args = parser.parse_args()
    if args.frames < 0:
        parser.error("frames must be nonnegative")
    notes = run(args.backend, case=args.case, output=args.output, frames=args.frames)
    print(json.dumps({"case": args.case, "backend": args.backend, "diagnostics": notes}))


if __name__ == "__main__":
    main()
