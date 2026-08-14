from __future__ import annotations

import argparse
import csv
import json
import platform
import re
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import mean, median

from app.config import Settings
from app.services.audio import AudioTools, ExternalToolError
from app.services.lyrics import LyricsProcessor


def _song_number(path: Path) -> int:
    match = re.match(r"(\d+)_", path.name)
    if not match:
        raise ValueError(f"song filename has no numeric prefix: {path.name}")
    return int(match.group(1))


def _summarize(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0}
    ordered = sorted(values)
    return {
        "count": len(values),
        "mean": round(mean(values), 4),
        "median": round(median(values), 4),
        "minimum": round(ordered[0], 4),
        "maximum": round(ordered[-1], 4),
        "total": round(sum(values), 4),
    }


def run(songs_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    audio_by_number = {_song_number(path): path for path in songs_dir.glob("*.mp3")}
    lyrics_by_number = {_song_number(path): path for path in songs_dir.glob("*.md")}
    numbers = sorted(set(audio_by_number) | set(lyrics_by_number))
    processor = LyricsProcessor()
    audio_tools = AudioTools(Settings(data_dir=output_dir))
    rows: list[dict[str, object]] = []

    for number in numbers:
        audio_path = audio_by_number.get(number)
        lyrics_path = lyrics_by_number.get(number)
        row: dict[str, object] = {
            "song_id": number,
            "audio_file": audio_path.name if audio_path else "",
            "lyrics_file": lyrics_path.name if lyrics_path else "",
            "audio_present": audio_path is not None,
            "audio_decodable": False,
            "audio_error": "",
            "lyrics_present": lyrics_path is not None,
            "lyrics_usable": False,
            "lyric_lines": 0,
            "lyric_units": 0,
            "thai_units": 0,
            "non_thai_units": 0,
            "code_switched_lines": 0,
        }
        if lyrics_path is not None:
            raw_lyrics = lyrics_path.read_text(encoding="utf-8").strip()
            if raw_lyrics:
                document = processor.process(raw_lyrics)
                languages_by_line = [
                    {unit.language for unit in line.syllables} for line in document.lines
                ]
                units = [unit for line in document.lines for unit in line.syllables]
                row.update(
                    lyrics_usable=True,
                    lyric_lines=len(document.lines),
                    lyric_units=len(units),
                    thai_units=sum(unit.language == "th" for unit in units),
                    non_thai_units=sum(unit.language != "th" for unit in units),
                    code_switched_lines=sum(len(languages) > 1 for languages in languages_by_line),
                )

        if audio_path is not None:
            try:
                source_info = audio_tools.probe(audio_path)
                with tempfile.TemporaryDirectory(prefix="viora-decode-") as temporary:
                    decoded_path = Path(temporary) / "decoded.wav"
                    started = time.perf_counter()
                    decoded_info = audio_tools.decode(audio_path, decoded_path)
                    decode_seconds = time.perf_counter() - started
                row.update(
                    audio_decodable=True,
                    duration_seconds=round(source_info.duration_seconds, 4),
                    source_sample_rate=source_info.sample_rate,
                    source_channels=source_info.channels,
                    decoded_sample_rate=decoded_info.sample_rate,
                    decode_seconds=round(decode_seconds, 4),
                    decode_rtf=round(decode_seconds / source_info.duration_seconds, 6),
                )
            except ExternalToolError as error:
                row["audio_error"] = str(error)
        rows.append(row)

    fieldnames = list(rows[0])
    with (output_dir / "corpus_results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    usable = [row for row in rows if row["lyrics_usable"]]
    paired_usable = [row for row in usable if row["audio_decodable"]]
    durations = [float(row["duration_seconds"]) for row in rows if "duration_seconds" in row]
    decode_times = [float(row["decode_seconds"]) for row in rows if "decode_seconds" in row]
    decode_rtfs = [float(row["decode_rtf"]) for row in rows if "decode_rtf" in row]
    summary = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "songs_directory": str(songs_dir.resolve()),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "ffmpeg": subprocess.run(
                ["ffmpeg", "-version"], capture_output=True, text=True, check=True
            ).stdout.splitlines()[0],
        },
        "audio_files": len(audio_by_number),
        "lyrics_files": len(lyrics_by_number),
        "usable_lyrics": len(usable),
        "empty_lyrics_song_ids": [row["song_id"] for row in rows if not row["lyrics_usable"]],
        "decodable_audio": sum(bool(row["audio_decodable"]) for row in rows),
        "invalid_audio_song_ids": [row["song_id"] for row in rows if not row["audio_decodable"]],
        "paired_usable_songs": len(paired_usable),
        "duration_seconds": _summarize(durations),
        "decode_seconds": _summarize(decode_times),
        "decode_rtf": _summarize(decode_rtfs),
        "lyric_lines": _summarize([float(row["lyric_lines"]) for row in usable]),
        "lyric_units": _summarize([float(row["lyric_units"]) for row in usable]),
        "total_thai_units": sum(int(row["thai_units"]) for row in usable),
        "total_non_thai_units": sum(int(row["non_thai_units"]) for row in usable),
        "total_code_switched_lines": sum(int(row["code_switched_lines"]) for row in usable),
    }
    (output_dir / "corpus_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("songs_dir", type=Path)
    parser.add_argument("--output", type=Path, default=Path("experiments/results"))
    arguments = parser.parse_args()
    run(arguments.songs_dir, arguments.output)


if __name__ == "__main__":
    main()
