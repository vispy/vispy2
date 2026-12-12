"""GRID-ORDER-1 section 5.3: source grids follow complete twin-Axes blocks."""

from __future__ import annotations

import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import FixedLocator  # noqa: E402

from vispy2.mpl_bridge import compile_figure  # noqa: E402


@pytest.mark.parametrize("host_first", [True, False])
@pytest.mark.parametrize("axisbelow, own_cut", [(True, None), ("line", 0), (False, 1)])
def test_twin_grid_cuts_include_every_earlier_axes(host_first, axisbelow, own_cut):
    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    host = figure.subplots()
    host.bar([0, 1, 2], [2, 3, 4])  # One primitive visual, zorder 1.
    host.plot([0, 1, 2], [4, 2, 1])  # One path visual, zorder 2.
    twin = host.twinx()
    twin.plot([0, 1, 2], [10, 20, 15])  # One path in the other Axes block.
    host.set_zorder(0 if host_first else 2)
    twin.set_zorder(1)
    if not host_first:
        host.patch.set_visible(False)  # Only the bottom Axes may show a patch.
    host.set_axisbelow(axisbelow)
    host.grid(True)
    twin.set_axisbelow(True)
    twin.grid(True, axis="y")

    scene = compile_figure(figure).scene
    assert len(scene.attachments) == 3
    guides = {g.id: g for g in scene.axis_guides}
    # The source contains exactly two host visuals and one twin visual. With the
    # host last, its grid must follow the earlier twin even below its own data.
    host_cut = own_cut if host_first else (0 if own_cut is None else own_cut + 1)
    assert guides["mpl:guide:0:x"].grid_z_order == host_cut
    assert guides["mpl:guide:0:y"].grid_z_order == host_cut
    assert guides["mpl:guide:1:y"].grid_z_order == (1 if host_first else None)
    assert guides["mpl:guide:1:y"].domain_id is not None
    assert guides["mpl:guide:1:y"].grid_visible


@pytest.mark.parametrize("axisbelow, expected", [(True, None), ("line", 0), (False, 1)])
def test_primary_minor_only_grid_uses_the_axis_draw_rank(axisbelow, expected):
    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.bar([0, 1, 2], [2, 3, 4])
    ax.plot([0, 1, 2], [4, 2, 1])
    ax.xaxis.set_minor_locator(FixedLocator([0.25, 1.25]))
    ax.tick_params(which="minor", bottom=True)
    ax.grid(True, which="minor", axis="x")
    ax.set_axisbelow(axisbelow)

    scene = compile_figure(figure).scene
    guide = next(g for g in scene.axis_guides if g.id == "mpl:guide:0:x")
    assert not guide.grid_visible
    assert guide.minor_grid_visible
    assert guide.grid_z_order == expected


def test_nonbottom_opaque_white_twin_patch_is_not_treated_as_absent():
    from vispy2.mpl_bridge.axes2 import TWIN_PATCH
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    host = figure.subplots()
    host.plot([0, 1], [0, 1])
    twin = host.twinx()
    twin.plot([0, 1], [10, 20])
    host.set_zorder(2)
    twin.set_zorder(1)
    # Matplotlib automatically transfers patch visibility to the bottom Axes
    # when its zorder changes. Explicitly show the upper patch afterwards.
    host.patch.set_visible(True)
    # A white patch still obscures earlier data on a white figure. The bounded
    # twin profile refuses this rather than drawing the covered curve on top.
    with pytest.raises(SemanticImportError) as error:
        compile_figure(figure)
    assert error.value.code == TWIN_PATCH


def test_shared_plot_face_comes_from_the_bottom_axes():
    from matplotlib.colors import to_rgba

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    host = figure.subplots()
    host.plot([0, 1], [0, 1])
    twin = host.twinx()
    twin.plot([0, 1], [10, 20])
    host.patch.set_visible(False)
    host.set_zorder(2)
    twin.set_zorder(1)
    twin.patch.set_visible(True)
    twin.set_facecolor("lightyellow")

    scene = compile_figure(figure).scene
    assert len(scene.views2d) == 1
    assert scene.views2d[0].plot_background_rgba == pytest.approx(to_rgba("lightyellow"))
