"""Apple Silicon capability detection and observed Ollama GPU offload."""
from __future__ import annotations

import platform
import subprocess


def sysctl(name):
    try:
        result = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=3)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def hardware():
    system, machine = platform.system(), platform.machine()
    mac = system == "Darwin"
    translated = sysctl("sysctl.proc_translated") == "1" if mac else False
    apple = mac and (machine == "arm64" or translated)
    memory = sysctl("hw.memsize") if mac else None
    memory_gib = round(int(memory) / 1024**3) if memory and memory.isdigit() else None
    batch = 8 if memory_gib is None or memory_gib <= 16 else 16 if memory_gib <= 32 else 32 if memory_gib < 96 else 64
    return {"system": system, "architecture": machine, "apple_silicon": apple,
            "native_apple_silicon": apple and not translated and machine == "arm64",
            "rosetta": translated, "memory_gib": memory_gib, "recommended_embedding_batch": batch,
            "acceleration_path": "Native macOS Ollama using Metal" if apple else "Local Ollama backend chosen by its runtime",
            "note": "Capability is not proof of GPU use. Check loaded-model size_vram with doctor --services or use --require-metal."}


def offload(ollama, require=False):
    info = hardware()
    aliases = {ollama.model, ollama.model if ":" in ollama.model else ollama.model + ":latest"}
    models = ollama.http.request("GET", "/api/ps").get("models", [])
    model = next((m for m in models if m.get("name") in aliases or m.get("model") in aliases), None)
    memory = model.get("size_vram", 0) if model else 0
    result = {"native_apple_silicon": info["native_apple_silicon"], "loaded": bool(model),
              "model": ollama.model, "reported_gpu_bytes": memory,
              "metal_offload_observed": bool(info["native_apple_silicon"] and memory > 0),
              "interpretation": "Positive GPU allocation on native Apple Silicon is evidence of Metal offload, not a throughput benchmark or proof every operation is GPU-resident."}
    if require and not result["metal_offload_observed"]:
        raise RuntimeError("Metal offload was not observed. Use native arm64 Python and native macOS Ollama; check ollama ps and model memory. Do not run Ollama inside the Linux Docker container on Mac.")
    return result
