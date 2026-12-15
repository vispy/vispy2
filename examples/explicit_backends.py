"""Run this file to open a Datoviz window, or call save_matplotlib() to save a PNG."""

from pathlib import Path

import vispy2 as vp


figure, axes = vp.subplots()
axes.scatter([-0.5, 0.0, 0.5], [0.0, 0.5, -0.25], size=[18, 30, 24])
# Leave space around the data for the markers.
axes.autoscale(margin=1.5)


def save_matplotlib(path: str | Path) -> None:
    """Save once. The figure opens and closes the Matplotlib session."""
    figure.savefig(path)


def show_datoviz() -> None:
    """Keep the session alive until the window closes."""
    with vp.open_session("datoviz") as session:
        figure.display(session, block=False)
        session.run()


if __name__ == "__main__":
    show_datoviz()
