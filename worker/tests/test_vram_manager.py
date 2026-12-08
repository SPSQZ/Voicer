"""Unit tests for VramLifecycleManager single-active-slot eviction."""

from __future__ import annotations

from src.vram_manager import VramLifecycleManager


class _FakeModel:
    def __init__(self, name: str) -> None:
        self.name = name
        self._loaded = False
        self.load_count = 0
        self.unload_count = 0

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        self._loaded = True
        self.load_count += 1

    def unload(self) -> None:
        self._loaded = False
        self.unload_count += 1


def test_vram_manager_evicts_previous_slot_on_switch():
    mgr = VramLifecycleManager()
    studio = _FakeModel("studio")
    live = _FakeModel("live")
    tts = _FakeModel("tts")

    mgr.register("studio", studio)
    mgr.register("live", live)
    mgr.register("tts", tts)

    mgr.acquire("studio")
    assert studio.is_loaded and not live.is_loaded and not tts.is_loaded

    mgr.acquire("live")
    assert not studio.is_loaded and live.is_loaded and not tts.is_loaded
    assert studio.unload_count == 1

    mgr.acquire("tts")
    assert not studio.is_loaded and not live.is_loaded and tts.is_loaded
    assert live.unload_count == 1

    # Re-acquiring already loaded slot is a no-op
    mgr.acquire("tts")
    assert tts.load_count == 1

    mgr.unload_all()
    assert mgr.active_slot is None
    assert not tts.is_loaded
