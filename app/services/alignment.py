from __future__ import annotations

import copy
import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import Settings
from ..models import LyricsDocument
from .lyrics import normalize_text


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    start: float
    end: float
    text: str


def _unit_weight(text: str) -> int:
    return max(1, len(text.strip()))


def _fill_line_timing(document: LyricsDocument, ranges: list[tuple[float, float, float]]) -> None:
    for line, (start, end, confidence) in zip(document.lines, ranges, strict=True):
        line.start = round(start, 3)
        line.end = round(max(start, end), 3)
        line.confidence = round(max(0.0, min(1.0, confidence)), 4)
        weights = [_unit_weight(unit.normalized) for unit in line.syllables]
        total = sum(weights)
        cursor = start
        for index, (unit, weight) in enumerate(zip(line.syllables, weights, strict=True)):
            unit.start = round(cursor, 3)
            next_cursor = (
                end if index == len(weights) - 1 else cursor + (end - start) * weight / total
            )
            unit.end = round(max(cursor, next_cursor), 3)
            unit.confidence = line.confidence
            cursor = next_cursor


class LyricsAligner:
    adapter_name = "base"
    production = False

    def align(
        self, vocal_path: Path, document: LyricsDocument, duration_seconds: float
    ) -> tuple[LyricsDocument, list[str]]:
        raise NotImplementedError


class ProportionalAligner(LyricsAligner):
    adapter_name = "stub"

    def align(
        self, vocal_path: Path, document: LyricsDocument, duration_seconds: float
    ) -> tuple[LyricsDocument, list[str]]:
        aligned = copy.deepcopy(document)
        line_weights = [
            sum(_unit_weight(unit.normalized) for unit in line.syllables) for line in aligned.lines
        ]
        total = sum(line_weights)
        cursor = 0.0
        ranges: list[tuple[float, float, float]] = []
        for index, weight in enumerate(line_weights):
            end = (
                duration_seconds
                if index == len(line_weights) - 1
                else cursor + duration_seconds * weight / total
            )
            ranges.append((cursor, end, 0.15))
            cursor = end
        _fill_line_timing(aligned, ranges)
        return aligned, [
            "Stub alignment distributes lyric units proportionally over song duration."
        ]


def _similarity(left: str, right: str) -> float:
    left_normalized = normalize_text(left).replace(" ", "").lower()
    right_normalized = normalize_text(right).replace(" ", "").lower()
    return difflib.SequenceMatcher(None, left_normalized, right_normalized).ratio()


def monotonic_segment_assignment(
    lines: list[str], segments: list[TranscriptSegment]
) -> list[int | None]:
    """Assign each lyric line to an ordered ASR segment with dynamic programming."""
    if not segments:
        return [None] * len(lines)
    line_count = len(lines)
    segment_count = len(segments)
    scores = [[_similarity(line, segment.text) for segment in segments] for line in lines]
    dp = [[float("-inf")] * segment_count for _ in range(line_count)]
    back = [[-1] * segment_count for _ in range(line_count)]
    for segment_index in range(segment_count):
        dp[0][segment_index] = scores[0][segment_index]
    for line_index in range(1, line_count):
        best_value = float("-inf")
        best_index = 0
        for segment_index in range(segment_count):
            if dp[line_index - 1][segment_index] > best_value:
                best_value = dp[line_index - 1][segment_index]
                best_index = segment_index
            dp[line_index][segment_index] = best_value + scores[line_index][segment_index]
            back[line_index][segment_index] = best_index
    final_index = max(range(segment_count), key=lambda item: dp[-1][item])
    assignment = [0] * line_count
    assignment[-1] = final_index
    for line_index in range(line_count - 1, 0, -1):
        assignment[line_index - 1] = back[line_index][assignment[line_index]]
    return [
        index if scores[line_index][index] >= 0.15 else None
        for line_index, index in enumerate(assignment)
    ]


class WhisperXAnchorAligner(LyricsAligner):
    adapter_name = "whisperx"
    production = True

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _transcribe(self, vocal_path: Path) -> list[TranscriptSegment]:
        try:
            import whisperx
        except ImportError as exc:
            raise RuntimeError("WhisperX adapter selected but whisperx is not installed") from exc
        model = whisperx.load_model(
            self.settings.whisper_model,
            self.settings.whisper_device,
            compute_type=self.settings.whisper_compute_type,
            language="th",
        )
        audio = whisperx.load_audio(str(vocal_path))
        result: dict[str, Any] = model.transcribe(audio, batch_size=8, language="th")
        return [
            TranscriptSegment(start=float(item["start"]), end=float(item["end"]), text=item["text"])
            for item in result.get("segments", [])
            if float(item["end"]) > float(item["start"])
        ]

    def align(
        self, vocal_path: Path, document: LyricsDocument, duration_seconds: float
    ) -> tuple[LyricsDocument, list[str]]:
        segments = self._transcribe(vocal_path)
        if not segments:
            raise RuntimeError("WhisperX produced no usable Thai vocal segments")
        assignment = monotonic_segment_assignment(
            [line.normalized_text for line in document.lines], segments
        )
        aligned = copy.deepcopy(document)
        fallback = ProportionalAligner()
        fallback_document, _ = fallback.align(vocal_path, document, duration_seconds)
        ranges: list[tuple[float, float, float]] = []
        warnings: list[str] = []
        for line_index, segment_index in enumerate(assignment):
            if segment_index is None:
                fallback_line = fallback_document.lines[line_index]
                ranges.append((fallback_line.start or 0.0, fallback_line.end or 0.0, 0.1))
                warnings.append(
                    f"Line {line_index + 1} had no reliable ASR anchor; timing was interpolated."
                )
                continue
            segment = segments[segment_index]
            confidence = _similarity(aligned.lines[line_index].normalized_text, segment.text)
            ranges.append((segment.start, segment.end, confidence))
        # Repair overlaps while preserving global order.
        repaired: list[tuple[float, float, float]] = []
        cursor = 0.0
        for start, end, confidence in ranges:
            start = max(cursor, start)
            end = max(start + 0.05, end)
            repaired.append((start, min(duration_seconds, end), confidence))
            cursor = end
        _fill_line_timing(aligned, repaired)
        warnings.append(
            "WhisperX currently supplies coarse Thai anchors; syllables are duration-weighted "
            "inside each anchor until a Thai singing CTC checkpoint is configured."
        )
        return aligned, warnings


def build_aligner(settings: Settings) -> LyricsAligner:
    if settings.aligner == "whisperx":
        return WhisperXAnchorAligner(settings)
    if settings.aligner == "stub":
        return ProportionalAligner()
    raise ValueError(f"unsupported aligner adapter: {settings.aligner}")
