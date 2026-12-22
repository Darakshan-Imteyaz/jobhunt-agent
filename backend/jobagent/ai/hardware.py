"""Hardware detection and local-model recommendations (nothing is downloaded automatically)."""
from __future__ import annotations

import ctypes
import os
import platform
import sys


def total_ram_gb() -> float | None:
    try:
        if sys.platform == "win32":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
            return round(stat.ullTotalPhys / 1024 ** 3, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)
    except (ValueError, OSError, AttributeError):
        return None


def hardware_summary() -> dict:
    ram = total_ram_gb()
    machine = platform.machine().lower()
    apple_silicon = sys.platform == "darwin" and machine in ("arm64", "aarch64")
    return {
        "os": platform.system(), "os_version": platform.release(), "arch": machine,
        "cpu_count": os.cpu_count(), "ram_gb": ram, "apple_silicon": apple_silicon,
        "gpu_note": "Apple Silicon unified memory can accelerate local models" if apple_silicon else
                    "No GPU is required; CPU inference is slower but works",
        "recommendations": recommend_models(ram),
    }


def recommend_models(ram_gb: float | None) -> list[dict]:
    """Conservative recommendations for Ollama-style quantised (Q4) models.

    Model sizes are approximate download sizes; the user installs them explicitly
    (e.g. ``ollama pull <name>``). Leave ~4 GB for the OS + this app.
    """
    small = [
        {"name": "qwen2.5:1.5b", "size_gb": 1.0, "use": "Resume/job analysis on low-memory machines", "tier": "light"},
        {"name": "llama3.2:3b", "size_gb": 2.0, "use": "Good balance for 8 GB machines", "tier": "balanced"},
        {"name": "qwen2.5:3b", "size_gb": 1.9, "use": "Good structured (JSON) extraction for 8 GB machines", "tier": "balanced"},
    ]
    medium = [{"name": "qwen2.5:7b", "size_gb": 4.7, "use": "Higher-quality analysis (16 GB+ recommended)", "tier": "quality"},
              {"name": "llama3.1:8b", "size_gb": 4.9, "use": "Higher-quality analysis (16 GB+ recommended)", "tier": "quality"}]
    embed = [{"name": "nomic-embed-text", "size_gb": 0.3, "use": "Semantic job matching (embeddings)", "tier": "embedding"}]
    if ram_gb is None:
        return small[:2] + embed
    if ram_gb < 7:
        return small[:1] + embed
    if ram_gb < 14:
        return small + embed
    return small[1:] + medium + embed
