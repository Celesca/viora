from app.services.alignment import (
    ProportionalAligner,
    TranscriptSegment,
    monotonic_segment_assignment,
)
from app.services.lyrics import LyricsProcessor


def test_monotonic_assignment_keeps_lyric_order() -> None:
    segments = [
        TranscriptSegment(0.0, 1.0, "ฉันรักเธอ"),
        TranscriptSegment(1.0, 2.0, "ในทุกวัน"),
        TranscriptSegment(2.0, 3.0, "จะรักเธอ"),
    ]
    assignment = monotonic_segment_assignment(["ฉันรักเธอ", "จะรักเธอ"], segments)
    assert assignment == [0, 2]


def test_proportional_alignment_is_complete_and_monotonic(tmp_path) -> None:
    document = LyricsProcessor().process("ฉันรักเธอ\nในทุกวัน")
    aligned, warnings = ProportionalAligner().align(tmp_path / "unused.wav", document, 10.0)
    assert warnings
    assert aligned.lines[0].start == 0.0
    assert aligned.lines[-1].end == 10.0
    previous = 0.0
    for line in aligned.lines:
        for unit in line.syllables:
            assert unit.start is not None and unit.end is not None
            assert unit.start >= previous
            assert unit.end >= unit.start
            previous = unit.end
