from app.models import PitchFrame, ScoringRequest
from app.services.scoring import calculate_reference_similarity


def _contour(shift_semitones: float = 0.0) -> list[PitchFrame]:
    return [
        PitchFrame(
            time=index * 0.02,
            frequency_hz=None,
            midi_pitch=60.0 + shift_semitones,
            voiced_probability=1.0,
        )
        for index in range(20)
    ]


def test_pitch_score_decreases_for_larger_controlled_shift() -> None:
    reference = _contour()
    exact = calculate_reference_similarity(
        ScoringRequest(reference=reference, performance=_contour())
    )
    shifted_100 = calculate_reference_similarity(
        ScoringRequest(reference=reference, performance=_contour(1.0))
    )
    shifted_200 = calculate_reference_similarity(
        ScoringRequest(reference=reference, performance=_contour(2.0))
    )

    assert exact.pitch > shifted_100.pitch > shifted_200.pitch
    assert exact.overall > shifted_100.overall > shifted_200.overall


def test_missing_performance_lowers_coverage_and_rhythm() -> None:
    reference = _contour()
    partial = _contour()[:10]
    result = calculate_reference_similarity(
        ScoringRequest(
            reference=reference,
            performance=partial,
            maximum_time_delta=0.01,
        )
    )

    assert result.coverage == 50.0
    assert result.rhythm < 100.0
