from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    cors_origins: tuple[str, ...] = ("http://127.0.0.1:3000", "http://localhost:3000")
    separator: str = "stub"
    aligner: str = "stub"
    pitch_extractor: str = "stub"
    whisper_model: str = "large-v3"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    demucs_model: str = "htdemucs"
    max_upload_mb: int = 250
    allow_stub_artifacts: bool = True

    @classmethod
    def from_env(cls) -> Settings:
        base = Path(os.getenv("VIORA_DATA_DIR", "data")).expanduser().resolve()
        return cls(
            data_dir=base,
            ffmpeg_binary=os.getenv("VIORA_FFMPEG", "ffmpeg"),
            ffprobe_binary=os.getenv("VIORA_FFPROBE", "ffprobe"),
            cors_origins=tuple(
                origin.strip()
                for origin in os.getenv(
                    "VIORA_CORS_ORIGINS",
                    "http://127.0.0.1:3000,http://localhost:3000",
                ).split(",")
                if origin.strip()
            ),
            separator=os.getenv("VIORA_SEPARATOR", "stub").strip().lower(),
            aligner=os.getenv("VIORA_ALIGNER", "stub").strip().lower(),
            pitch_extractor=os.getenv("VIORA_PITCH_EXTRACTOR", "stub").strip().lower(),
            whisper_model=os.getenv("VIORA_WHISPER_MODEL", "large-v3"),
            whisper_device=os.getenv("VIORA_WHISPER_DEVICE", "cpu"),
            whisper_compute_type=os.getenv("VIORA_WHISPER_COMPUTE_TYPE", "int8"),
            demucs_model=os.getenv("VIORA_DEMUCS_MODEL", "htdemucs"),
            max_upload_mb=int(os.getenv("VIORA_MAX_UPLOAD_MB", "250")),
            allow_stub_artifacts=_env_bool("VIORA_ALLOW_STUB_ARTIFACTS", True),
        )
