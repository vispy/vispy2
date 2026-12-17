import pytest

from benchmarks import fps


def runs():
    return [
        dict(
            case=name,
            backend=backend,
            input_sha256="same",
            frames=2,
            seconds=s,
            observations=list(range(fps.WARMUP + 2)),
        )
        for name in fps.CASES
        for backend in ("native", "qtagg")
        for s in (1, 2, 4)
    ]


def test_window_throughput():
    rates = fps.summarize(runs(), 3, 2)
    assert rates["positions"]["native"] == dict(median=1, low=0.5, high=2)


@pytest.mark.parametrize("problem", ["missing", "input", "dropped", "unchanged"])
def test_invalid_stream(problem):
    rows = runs()
    obs = rows[0]["observations"]
    if problem == "missing":
        rows.pop()
    elif problem == "input":
        rows[0]["input_sha256"] = "different"
    elif problem == "dropped":
        obs.pop()
    else:
        obs[-1] = obs[-2]
    with pytest.raises(ValueError):
        fps.summarize(rows, 3, 2)


def test_unchanged_window_times_out(monkeypatch):
    clock = iter([0, 3])
    monkeypatch.setattr(fps.time, "perf_counter", lambda: next(clock))
    with pytest.raises(RuntimeError, match="pixels"):
        fps.observe(type("Window", (), {"sample": lambda self: 123})(), 123)
