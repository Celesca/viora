from __future__ import annotations

import math
from pathlib import Path

from ..config import Settings
from ..models import PitchFrame


def frequency_to_midi(frequency_hz: float) -> float:
    return 69.0 + 12.0 * math.log2(frequency_hz / 440.0)


class PitchExtractor:
    adapter_name = "base"
    production = False

    def extract(
        self, vocal_path: Path, duration_seconds: float
    ) -> tuple[list[PitchFrame], list[str]]:
        raise NotImplementedError


class StubPitchExtractor(PitchExtractor):
    adapter_name = "stub"

    def extract(
        self, vocal_path: Path, duration_seconds: float
    ) -> tuple[list[PitchFrame], list[str]]:
        frames = [
            PitchFrame(
                time=round(time, 3), frequency_hz=None, midi_pitch=None, voiced_probability=0.0
            )
            for time in (0.0, duration_seconds)
        ]
        return frames, ["Stub pitch extraction created an unvoiced contour."]


class PyinPitchExtractor(PitchExtractor):
    adapter_name = "pyin"
    production = True

    def extract(
        self, vocal_path: Path, duration_seconds: float
    ) -> tuple[list[PitchFrame], list[str]]:
        try:
            import librosa
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("pYIN adapter selected but librosa/numpy are not installed") from exc
        audio, sample_rate = librosa.load(vocal_path, sr=22050, mono=True)
        f0, voiced_flag, voiced_probability = librosa.pyin(
            audio,
            fmin=librosa.note_to_hz("C2"),
            fmax=librosa.note_to_hz("C7"),
            sr=sample_rate,
            frame_length=2048,
            hop_length=256,
        )
        times = librosa.times_like(f0, sr=sample_rate, hop_length=256)
        frames: list[PitchFrame] = []
        for time, frequency, voiced, probability in zip(
            times, f0, voiced_flag, voiced_probability, strict=True
        ):
            is_voiced = bool(voiced) and bool(np.isfinite(frequency))
            value = float(frequency) if is_voiced else None
            frames.append(
                PitchFrame(
                    time=round(float(time), 4),
                    frequency_hz=round(value, 4) if value else None,
                    midi_pitch=round(frequency_to_midi(value), 4) if value else None,
                    voiced_probability=round(float(probability or 0.0), 4),
                )
            )
        return frames, []


def build_pitch_extractor(settings: Settings) -> PitchExtractor:
    if settings.pitch_extractor == "pyin":
        return PyinPitchExtractor()
    if settings.pitch_extractor == "stub":
        return StubPitchExtractor()
    raise ValueError(f"unsupported pitch extractor adapter: {settings.pitch_extractor}")
