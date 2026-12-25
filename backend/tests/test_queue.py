from __future__ import annotations

from app.core.queue import enqueue, redis_available


def test_queue_fallback_runs_synchronously(monkeypatch) -> None:
    import app.core.queue as queue_mod

    monkeypatch.setattr(queue_mod, "_redis", lambda: None)
    assert redis_available() is False

    state = {"ran": False}

    def task(value: int) -> int:
        state["ran"] = True
        return value + 1

    result = enqueue(task, 41)
    assert result is None
    assert state["ran"] is True


def test_queue_fallback_swallows_exceptions(monkeypatch) -> None:
    import app.core.queue as queue_mod

    monkeypatch.setattr(queue_mod, "_redis", lambda: None)

    def boom() -> None:
        raise RuntimeError("boom")

    # Should not propagate.
    assert enqueue(boom) is None
