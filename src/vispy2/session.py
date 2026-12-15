"""GSP session conveniences that preserve the producer/backend boundary."""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING

from gsp import BackendError
from gsp.backends import BackendSession, open_session as _open_session

if TYPE_CHECKING:
    from gsp.path_rendering import PathRenderingOptions


def open_session(
    backend: str,
    *,
    require: Collection[str] = (),
    adaptation: Collection[str] = (),
    path_rendering: PathRenderingOptions | None = None,
) -> BackendSession:
    """Open an explicit caller-owned GSP backend session."""
    if path_rendering is None:
        return _open_session(backend, require=require, adaptation=adaptation)
    return _open_session(
        backend, require=require, adaptation=adaptation, path_rendering=path_rendering
    )


def require_session(
    backend: str,
    *,
    extra: str,
    require: Collection[str] = (),
    path_rendering: PathRenderingOptions | None = None,
) -> BackendSession:
    """Open a convenience session with an actionable optional-extra error."""
    try:
        if path_rendering is None:
            return open_session(backend, require=require)
        return open_session(backend, require=require, path_rendering=path_rendering)
    except BackendError as exc:
        if extra not in {"matplotlib", "datoviz"}:
            raise
        raise RuntimeError(
            f"the {backend!r} backend is unavailable; install vispy2[{extra}] "
            f"and inspect gsp.discover_backends(probe=True): {exc}"
        ) from exc
