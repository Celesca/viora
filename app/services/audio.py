from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings


class ExternalToolError(RuntimeError):
    pass


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "external command failed"
        raise ExternalToolError(f"{command[0]} failed: {message[-2000:]}")
    return result


@dataclass(frozen=True, slots=True)
class AudioInfo:
    duration_seconds: float
    sample_rate: int
    channels: int


class AudioTools:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def available(self) -> bool:
        return shutil.which(self.settings.ffmpeg_binary) is not None

    def decode(self, source: Path, destination: Path) -> AudioInfo:
        destination.parent.mkdir(parents=True, exist_ok=True)
        _run(
            [
                self.settings.ffmpeg_binary,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-vn",
                "-ac",
                "2",
                "-ar",
                "44100",
                "-c:a",
                "pcm_s16le",
                str(destination),
            ]
        )
        return self.probe(destination)

    def probe(self, source: Path) -> AudioInfo:
        result = _run(
            [
                self.settings.ffprobe_binary,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=sample_rate,channels:format=duration",
                "-of",
                "json",
                str(source),
            ]
        )
        payload = json.loads(result.stdout)
        stream = payload["streams"][0]
        return AudioInfo(
            duration_seconds=float(payload["format"]["duration"]),
            sample_rate=int(stream["sample_rate"]),
            channels=int(stream["channels"]),
        )


class SourceSeparator:
    adapter_name = "base"
    production = False

    def separate(self, decoded_audio: Path, artifact_dir: Path) -> tuple[Path, Path, list[str]]:
        raise NotImplementedError


class StubSeparator(SourceSeparator):
    adapter_name = "stub"

    def separate(self, decoded_audio: Path, artifact_dir: Path) -> tuple[Path, Path, list[str]]:
        vocal = artifact_dir / "reference_vocal.wav"
        accompaniment = artifact_dir / "accompaniment.wav"
        shutil.copy2(decoded_audio, vocal)
        shutil.copy2(decoded_audio, accompaniment)
        warning = (
            "Stub separation copied the mixture to both stems; install Demucs and set "
            "VIORA_SEPARATOR=demucs for real source separation."
        )
        return vocal, accompaniment, [warning]


class DemucsSeparator(SourceSeparator):
    adapter_name = "demucs"
    production = True

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def separate(self, decoded_audio: Path, artifact_dir: Path) -> tuple[Path, Path, list[str]]:
        demucs_root = artifact_dir / "demucs"
        _run(
            [
                sys.executable,
                "-m",
                "demucs",
                "--two-stems=vocals",
                "-n",
                self.settings.demucs_model,
                "-o",
                str(demucs_root),
                str(decoded_audio),
            ]
        )
        output = demucs_root / self.settings.demucs_model / decoded_audio.stem
        source_vocal = output / "vocals.wav"
        source_accompaniment = output / "no_vocals.wav"
        if not source_vocal.is_file() or not source_accompaniment.is_file():
            raise ExternalToolError("Demucs completed but expected stems were not created")
        vocal = artifact_dir / "reference_vocal.wav"
        accompaniment = artifact_dir / "accompaniment.wav"
        shutil.move(source_vocal, vocal)
        shutil.move(source_accompaniment, accompaniment)
        shutil.rmtree(demucs_root, ignore_errors=True)
        return vocal, accompaniment, []


def build_separator(settings: Settings) -> SourceSeparator:
    if settings.separator == "demucs":
        return DemucsSeparator(settings)
    if settings.separator == "stub":
        return StubSeparator()
    raise ValueError(f"unsupported separator adapter: {settings.separator}")
