from __future__ import annotations

import bisect
import math

from ..models import PitchFrame, ScoringRequest, ScoringResult


def _nearest_frame(
    frames: list[PitchFrame], times: list[float], target: float
) -> PitchFrame | None:
    insertion = bisect.bisect_left(times, target)
    candidates = frames[max(0, insertion - 1) : min(len(frames), insertion + 1)]
    if not candidates:
        return None
    return min(candidates, key=lambda frame: abs(frame.time - target))


def calculate_reference_similarity(request: ScoringRequest) -> ScoringResult:
    """Score timed user pitch against one reference, following the paper equations."""
    reference = sorted(request.reference, key=lambda frame: frame.time)
    performance = sorted(request.performance, key=lambda frame: frame.time)
    performance_times = [frame.time for frame in performance]

    expected_voiced = 0
    jointly_voiced = 0
    false_positive_voicing = 0
    pitch_weight = 0.0
    weighted_pitch_score = 0.0
    weighted_absolute_error = 0.0

    for reference_frame in reference:
        user_frame = _nearest_frame(performance, performance_times, reference_frame.time)
        if user_frame is not None:
            delta = abs(user_frame.time - reference_frame.time)
            if delta > request.maximum_time_delta:
                user_frame = None

        reference_is_voiced = (
            reference_frame.midi_pitch is not None
            and reference_frame.voiced_probability >= request.voicing_threshold
        )
        user_is_voiced = (
            user_frame is not None
            and user_frame.midi_pitch is not None
            and user_frame.voiced_probability >= request.voicing_threshold
        )

        if reference_is_voiced:
            expected_voiced += 1
        elif user_is_voiced:
            false_positive_voicing += 1

        if not (reference_is_voiced and user_is_voiced and user_frame is not None):
            continue

        jointly_voiced += 1
        reference_pitch = reference_frame.midi_pitch + request.reference_key_shift_semitones
        cents_error = 100.0 * (user_frame.midi_pitch - reference_pitch)
        confidence = min(
            reference_frame.voiced_probability,
            user_frame.voiced_probability,
        )
        frame_score = math.exp(-abs(cents_error) / request.tolerance_cents)
        weighted_pitch_score += confidence * frame_score
        weighted_absolute_error += confidence * abs(cents_error)
        pitch_weight += confidence

    missed_voicing = expected_voiced - jointly_voiced
    coverage = jointly_voiced / expected_voiced if expected_voiced else 0.0
    rhythm_denominator = 2 * jointly_voiced + false_positive_voicing + missed_voicing
    rhythm = 2 * jointly_voiced / rhythm_denominator if rhythm_denominator else 0.0
    pitch = weighted_pitch_score / pitch_weight if pitch_weight else 0.0
    mean_error = weighted_absolute_error / pitch_weight if pitch_weight else None
    overall = 0.60 * pitch + 0.25 * rhythm + 0.15 * coverage

    return ScoringResult(
        pitch=round(100 * pitch, 2),
        rhythm=round(100 * rhythm, 2),
        coverage=round(100 * coverage, 2),
        overall=round(100 * overall, 2),
        jointly_voiced_frames=jointly_voiced,
        expected_voiced_frames=expected_voiced,
        analyzed_reference_frames=len(reference),
        mean_absolute_cents_error=round(mean_error, 2) if mean_error is not None else None,
    )
