from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import mean, median

from app.config import Settings
from app.services.audio import AudioTools
from app.services.pitch import PyinPitchExtractor


def _write_results(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _summary(values: list[float]) -> dict[str, float]:
    return {
        "mean": round(mean(values), 4),
        "median": round(median(values), 4),
        "minimum": round(min(values), 4),
        "maximum": round(max(values), 4),
        "total": round(sum(values), 4),
    }


def run(songs_dir: Path, corpus_csv: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    stems_dir = output_dir / "stems"
    stems_dir.mkdir(exist_ok=True)
    with corpus_csv.open(encoding="utf-8", newline="") as stream:
        corpus_rows = list(csv.DictReader(stream))
    valid_rows = [row for row in corpus_rows if row["audio_decodable"] == "True"]
    settings = Settings(data_dir=output_dir, separator="demucs", pitch_extractor="pyin")
    audio_tools = AudioTools(settings)
    pitch_extractor = PyinPitchExtractor()
    results_path = output_dir / "audio_results.csv"
    existing_by_id: dict[int, dict[str, object]] = {}
    if results_path.is_file():
        with results_path.open(encoding="utf-8", newline="") as stream:
            existing_by_id = {
                int(row["song_id"]): dict(row) for row in csv.DictReader(stream)
            }
    rows: list[dict[str, object]] = []

    for position, corpus_row in enumerate(valid_rows, start=1):
        song_id = int(corpus_row["song_id"])
        source = songs_dir / corpus_row["audio_file"]
        duration = float(corpus_row["duration_seconds"])
        song_output = stems_dir / f"{song_id:02d}"
        vocal_output = song_output / "vocals.wav"
        accompaniment_output = song_output / "accompaniment.wav"
        if (
            song_id in existing_by_id
            and vocal_output.is_file()
            and accompaniment_output.is_file()
        ):
            rows.append(existing_by_id[song_id])
            print(f"[{position}/{len(valid_rows)}] song {song_id}: using cached result", flush=True)
            continue
        print(f"[{position}/{len(valid_rows)}] song {song_id}: separating", flush=True)

        with tempfile.TemporaryDirectory(prefix=f"viora-{song_id:02d}-") as temporary:
            temporary_path = Path(temporary)
            decoded = temporary_path / f"song_{song_id:02d}.wav"
            audio_tools.decode(source, decoded)
            demucs_output = temporary_path / "demucs"
            started = time.perf_counter()
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "demucs",
                    "--two-stems=vocals",
                    "-n",
                    settings.demucs_model,
                    "-d",
                    "cpu",
                    "--shifts",
                    "0",
                    "-o",
                    str(demucs_output),
                    str(decoded),
                ],
                check=True,
            )
            separation_seconds = time.perf_counter() - started
            generated = demucs_output / settings.demucs_model / decoded.stem
            song_output.mkdir(exist_ok=True)
            shutil.move(generated / "vocals.wav", vocal_output)
            shutil.move(generated / "no_vocals.wav", accompaniment_output)

        print(f"[{position}/{len(valid_rows)}] song {song_id}: extracting pYIN", flush=True)
        started = time.perf_counter()
        pitch_frames, _ = pitch_extractor.extract(vocal_output, duration)
        pitch_seconds = time.perf_counter() - started
        voiced_frames = sum(frame.midi_pitch is not None for frame in pitch_frames)
        row = {
            "song_id": song_id,
            "duration_seconds": round(duration, 4),
            "separation_seconds": round(separation_seconds, 4),
            "separation_rtf": round(separation_seconds / duration, 6),
            "pitch_seconds": round(pitch_seconds, 4),
            "pitch_rtf": round(pitch_seconds / duration, 6),
            "pitch_frames": len(pitch_frames),
            "voiced_frames": voiced_frames,
            "voiced_ratio": round(voiced_frames / len(pitch_frames), 6),
        }
        rows.append(row)
        _write_results(results_path, rows)
        print(json.dumps(row), flush=True)

    separation_seconds = [float(row["separation_seconds"]) for row in rows]
    separation_rtfs = [float(row["separation_rtf"]) for row in rows]
    pitch_seconds = [float(row["pitch_seconds"]) for row in rows]
    pitch_rtfs = [float(row["pitch_rtf"]) for row in rows]
    voiced_ratios = [float(row["voiced_ratio"]) for row in rows]
    summary = {
        "songs": len(rows),
        "model": settings.demucs_model,
        "device": "cpu",
        "demucs_shifts": 0,
        "separation_seconds": _summary(separation_seconds),
        "separation_rtf": _summary(separation_rtfs),
        "pitch_seconds": _summary(pitch_seconds),
        "pitch_rtf": _summary(pitch_rtfs),
        "voiced_ratio": _summary(voiced_ratios),
    }
    (output_dir / "audio_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("songs_dir", type=Path)
    parser.add_argument(
        "--corpus-csv", type=Path, default=Path("experiments/results/corpus_results.csv")
    )
    parser.add_argument("--output", type=Path, default=Path("experiments/results"))
    arguments = parser.parse_args()
    run(arguments.songs_dir, arguments.corpus_csv, arguments.output)


if __name__ == "__main__":
    main()
