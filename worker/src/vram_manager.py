"""GPU VRAM lifecycle manager ensuring single active heavy speech model on 8 GB GPUs."""

from __future__ import annotations

import gc
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import torch


class ManagedModel(Protocol):
    def load(self) -> None: ...
    def unload(self) -> None: ...
    @property
    def is_loaded(self) -> bool: ...


@dataclass
class VramTelemetry:
    active_slot: str | None
    cuda_available: bool
    device_name: str
    allocated_mb: float
    reserved_mb: float
    peak_mb: float
    last_switch_ms: float
    last_inference_ms: float


class VramLifecycleManager:
    """Keeps at most one heavy model family resident in VRAM to avoid OOM on 8 GB GPUs."""

    def __init__(self, vram_soft_limit_mb: float = 6500.0) -> None:
        self._slots: dict[str, ManagedModel] = {}
        self._active_slot: str | None = None
        self._vram_soft_limit_mb = vram_soft_limit_mb
        self._last_switch_ms = 0.0
        self._last_inference_ms = 0.0

    @property
    def active_slot(self) -> str | None:
        return self._active_slot

    def register(self, slot_name: str, model: ManagedModel) -> None:
        self._slots[slot_name] = model

    def acquire(self, slot_name: str) -> ManagedModel:
        if slot_name not in self._slots:
            raise KeyError(f"Unknown model slot '{slot_name}'")

        if self._active_slot == slot_name and self._slots[slot_name].is_loaded:
            return self._slots[slot_name]

        t0 = time.perf_counter()
        # Evict any other currently loaded slot before loading the requested one
        for name, mod in self._slots.items():
            if name != slot_name and mod.is_loaded:
                mod.unload()

        self._cleanup_cuda()

        target = self._slots[slot_name]
        if not target.is_loaded:
            target.load()
        self._active_slot = slot_name
        self._last_switch_ms = (time.perf_counter() - t0) * 1000.0
        return target

    def unload_all(self) -> None:
        for mod in self._slots.values():
            if mod.is_loaded:
                mod.unload()
        self._active_slot = None
        self._cleanup_cuda()

    def record_inference_ms(self, elapsed_ms: float) -> None:
        self._last_inference_ms = elapsed_ms

    def telemetry(self) -> VramTelemetry:
        cuda_ok = torch.cuda.is_available()
        if cuda_ok:
            dev_name = torch.cuda.get_device_name(0)
            alloc_mb = torch.cuda.memory_allocated() / (1024**2)
            res_mb = torch.cuda.memory_reserved() / (1024**2)
            peak_mb = torch.cuda.max_memory_allocated() / (1024**2)
        else:
            dev_name = "CPU"
            alloc_mb = 0.0
            res_mb = 0.0
            peak_mb = 0.0
        return VramTelemetry(
            active_slot=self._active_slot,
            cuda_available=cuda_ok,
            device_name=dev_name,
            allocated_mb=round(alloc_mb, 1),
            reserved_mb=round(res_mb, 1),
            peak_mb=round(peak_mb, 1),
            last_switch_ms=round(self._last_switch_ms, 1),
            last_inference_ms=round(self._last_inference_ms, 1),
        )

    @staticmethod
    def _cleanup_cuda() -> None:
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
