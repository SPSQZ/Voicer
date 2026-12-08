"""Shared environment initialization for HuggingFace TLS and model caching on Windows."""

from __future__ import annotations

import os
from pathlib import Path

_BOOTSTRAPPED = False

ROOT_DIR = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT_DIR / "worker" / "models"
HF_CACHE_DIR = MODELS_DIR / "hf_cache"
SEED_VC_DIR = ROOT_DIR / "worker" / "vendor" / "seed-vc"
DATA_DIR = Path(os.environ.get("VOICER_DATA_DIR") or (ROOT_DIR / "app-data"))


def get_data_dir() -> Path:
    """Resolve writable app-data directory for presets, takes, and custom voices."""
    raw = os.environ.get("VOICER_DATA_DIR")
    p = Path(raw) if raw else DATA_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def bootstrap_env() -> None:
    """Configure Windows OS TLS truststore and shared HuggingFace cache directories once."""
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    get_data_dir()
    os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf_home"))

    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        pass

    _BOOTSTRAPPED = True
