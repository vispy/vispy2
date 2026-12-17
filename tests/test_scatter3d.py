import numpy as np
import pytest

import vispy2 as vp
from gsp.protocol import CoordinateSpace, PointVisual


def test_scatter3d_points_fit_and_attach() -> None:
    figure, axes = vp.subplots(projection="3d")
    points = axes.scatter(
        [[-1, 0, 3], [3, 4, 7]],
        color=[[255, 0, 0, 255], [0, 0, 255, 64]],
        size=[4, 12],
        id="cloud",
    )
    assert isinstance(points, PointVisual)
    assert points.coordinate_space is CoordinateSpace.DATA
    np.testing.assert_array_equal(points.sizes, [4, 12])
    np.testing.assert_array_equal(points.colors, [[255, 0, 0, 255], [0, 0, 255, 64]])
    axes.fit_camera()
    np.testing.assert_allclose(axes.view.camera.target, (1, 2, 5))
    scene = figure.to_scene()
    assert scene.visuals == (points,)
    assert scene.attachments[0].visual_id == "cloud"
    assert scene.attachments[0].view_id == axes.view.id


def test_scatter3d_xyz_and_validation() -> None:
    _, axes = vp.subplots(projection="3d")
    points = axes.scatter([1], [2], [3], color=[255, 0, 0, 128], alpha=0.5, size=7)
    np.testing.assert_array_equal(points.positions, [[1, 2, 3]])
    np.testing.assert_array_equal(points.colors, [[255, 0, 0, 64]])
    assert points.sizes == 7
    with pytest.raises(ValueError, match="both y and z"):
        axes.scatter([1], [2])
    with pytest.raises(ValueError, match="size"):
        axes.scatter([[1, 2, 3]], size=[1, 2])
    assert axes.visuals == [points]


def test_additive_points_are_explicit_and_survive_scene_creation() -> None:
    figure, axes = vp.subplots(projection="3d")
    points = axes.scatter([[0, 0, 0]], color=[128, 128, 255, 128], blend="additive")
    assert points.blend == figure.to_scene().visuals[0].blend == "additive"
    assert axes.scatter([[0, 0, 1]]).blend == "source_over"
    with pytest.raises(ValueError, match="blend"):
        axes.scatter([[1, 0, 0]], blend="screen")
