from __future__ import annotations

import csv
import json
from pathlib import Path

from app.models import PitchFrame, ScoringRequest
from app.services.scoring import calculate_reference_similarity


def _reference_contour() -> list[PitchFrame]:
    frames: list[PitchFrame] = []
    for index in range(500):
        time = index * 0.02
        phrase_position = time % 2.0
        voiced = phrase_position < 1.2
        pitch = 60.0 + 2.0 * ((time // 2.0) % 3) if voiced else None
        frames.append(
            PitchFrame(
                time=time,
                frequency_hz=None,
                midi_pitch=pitch,
                voiced_probability=1.0 if voiced else 0.0,
            )
        )
    return frames


def _transform(
    reference: list[PitchFrame],
    *,
    cents_shift: float = 0.0,
    delay_seconds: float = 0.0,
    coverage: float = 1.0,
) -> list[PitchFrame]:
    voiced_indices = [
        index for index, frame in enumerate(reference) if frame.midi_pitch is not None
    ]
    keep_voiced = int(len(voiced_indices) * coverage)
    allowed = set(voiced_indices[:keep_voiced])
    return [
        PitchFrame(
            time=frame.time + delay_seconds,
            frequency_hz=None,
            midi_pitch=(frame.midi_pitch + cents_shift / 100.0)
            if frame.midi_pitch is not None and index in allowed
            else None,
            voiced_probability=frame.voiced_probability if index in allowed else 0.0,
        )
        for index, frame in enumerate(reference)
    ]


def run(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    reference = _reference_contour()
    conditions = [
        ("reference", {}),
        ("pitch_100_cents", {"cents_shift": 100.0}),
        ("pitch_200_cents", {"cents_shift": 200.0}),
        ("delay_200_ms", {"delay_seconds": 0.2}),
        ("delay_500_ms", {"delay_seconds": 0.5}),
        ("coverage_75_percent", {"coverage": 0.75}),
        ("coverage_50_percent", {"coverage": 0.5}),
    ]
    rows: list[dict[str, object]] = []
    for condition, parameters in conditions:
        result = calculate_reference_similarity(
            ScoringRequest(
                reference=reference,
                performance=_transform(reference, **parameters),
                tolerance_cents=100.0,
                maximum_time_delta=0.04,
            )
        )
        rows.append({"condition": condition, **result.model_dump()})

    with (output_dir / "scoring_results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "frames": len(reference),
        "frame_hop_seconds": 0.02,
        "duration_seconds": 10.0,
        "tolerance_cents": 100.0,
        "maximum_time_delta_seconds": 0.04,
        "results": rows,
    }
    (output_dir / "scoring_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run(Path("experiments/results"))
