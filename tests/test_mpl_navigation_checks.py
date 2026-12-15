"""Regression cases for the two-panel X11 qualification probes."""

from types import SimpleNamespace

from tools.check_mpl_semantic import navigation_state, panel_checks


def test_pre_press_geometry_comes_from_solved_frame():
    nav = SimpleNamespace(
        view=SimpleNamespace(panel_id="left", x_range=(0, 10), y_range=(-1, 1)),
        panel_rect=SimpleNamespace(x=109, y=89, width=315, height=295),
    )
    solved = SimpleNamespace(x=80, y=48, width=364, height=332)
    snapshot = SimpleNamespace(panel=lambda key: SimpleNamespace(plot_rect_px=solved))
    renderer = SimpleNamespace(
        live_navigations={"left": nav}, resolve_partial_layout_snapshot=lambda: snapshot
    )
    assert navigation_state(renderer)[0]["rect"] == [80, 48, 364, 332]


def test_camera_isolation_and_layout_stability_are_independent():
    left = {"x": [0, 10], "y": [-1, 1], "rect": [80, 48, 364, 332]}
    right = {"x": [0, 8], "y": [0, 6], "rect": [521, 48, 364, 332]}

    def check(t, **changes):
        rows = [{"t": t, "state": [dict(left, x=[-2, 8]), dict(right, **changes)]}]
        return panel_checks([left, right], rows, {"resize": 2})

    assert all(check(1).values())
    assert not check(1, rect=[517, 48, 368, 332])["pre_resize_geometry"]
    assert all(check(3, rect=[549, 48, 400, 380]).values())
    assert not check(3, y=[1, 7])["panel_isolation"]
