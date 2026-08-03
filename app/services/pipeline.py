from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import Settings
from ..models import (
    Artifact,
    JobRecord,
    JobStatus,
    PackageManifest,
    StageName,
    StageState,
    utc_now,
)
from ..storage import JobStore
from .alignment import LyricsAligner, build_aligner
from .audio import AudioInfo, AudioTools, SourceSeparator, build_separator
from .lyrics import LyricsProcessor
from .pitch import PitchExtractor, build_pitch_extractor


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    if hasattr(payload, "model_dump"):
        value = payload.model_dump(mode="json")
    elif isinstance(payload, list) and payload and hasattr(payload[0], "model_dump"):
        value = [item.model_dump(mode="json") for item in payload]
    else:
        value = payload
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class PreparationPipeline:
    stage_progress = {
        StageName.VALIDATE: 10,
        StageName.SEPARATE: 38,
        StageName.LYRICS: 50,
        StageName.ALIGN: 72,
        StageName.PITCH: 88,
        StageName.PACKAGE: 100,
    }

    def __init__(
        self,
        settings: Settings,
        store: JobStore,
        *,
        audio_tools: AudioTools | None = None,
        separator: SourceSeparator | None = None,
        aligner: LyricsAligner | None = None,
        pitch_extractor: PitchExtractor | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.audio_tools = audio_tools or AudioTools(settings)
        self.separator = separator or build_separator(settings)
        self.lyrics_processor = LyricsProcessor()
        self.aligner = aligner or build_aligner(settings)
        self.pitch_extractor = pitch_extractor or build_pitch_extractor(settings)

    async def run(self, job_id: str) -> None:
        await asyncio.to_thread(self._run_sync, job_id)

    def _run_sync(self, job_id: str) -> None:
        record = self.store.get(job_id)
        record.status = JobStatus.RUNNING
        record.error = None
        self.store.save(record)
        context: dict[str, Any] = {}
        handlers: dict[StageName, Callable[[JobRecord, dict[str, Any]], None]] = {
            StageName.VALIDATE: self._validate,
            StageName.SEPARATE: self._separate,
            StageName.LYRICS: self._process_lyrics,
            StageName.ALIGN: self._align,
            StageName.PITCH: self._extract_pitch,
            StageName.PACKAGE: self._package,
        }
        try:
            for stage_name, handler in handlers.items():
                self._start_stage(record, stage_name)
                try:
                    handler(record, context)
                except Exception as exc:
                    self._fail_stage(record, stage_name, str(exc))
                    raise
                self._complete_stage(record, stage_name)
            record.status = JobStatus.COMPLETED
            record.progress = 100
            self.store.save(record)
        except Exception as exc:
            record.status = JobStatus.FAILED
            record.error = str(exc)
            self.store.save(record)

    def _stage(self, record: JobRecord, name: StageName):
        return next(stage for stage in record.stages if stage.name == name)

    def _start_stage(self, record: JobRecord, name: StageName) -> None:
        stage = self._stage(record, name)
        stage.state = StageState.RUNNING
        stage.started_at = utc_now()
        stage.message = None
        self.store.save(record)

    def _complete_stage(self, record: JobRecord, name: StageName) -> None:
        stage = self._stage(record, name)
        stage.state = StageState.COMPLETED
        stage.finished_at = utc_now()
        record.progress = self.stage_progress[name]
        self.store.save(record)

    def _fail_stage(self, record: JobRecord, name: StageName, message: str) -> None:
        stage = self._stage(record, name)
        stage.state = StageState.FAILED
        stage.finished_at = utc_now()
        stage.message = message
        self.store.save(record)

    def _warn(self, record: JobRecord, stage_name: StageName, warnings: list[str]) -> None:
        if not warnings:
            return
        record.warnings.extend(item for item in warnings if item not in record.warnings)
        stage = self._stage(record, stage_name)
        stage.degraded = True
        stage.message = " ".join(warnings)

    def _validate(self, record: JobRecord, context: dict[str, Any]) -> None:
        if not record.authorization_confirmed:
            raise ValueError("authorization confirmation is required")
        input_dir = self.store.input_dir(record.id)
        source_files = [item for item in input_dir.iterdir() if item.name != "lyrics.txt"]
        if len(source_files) != 1:
            raise ValueError("job must contain exactly one source audio file")
        lyrics_path = input_dir / "lyrics.txt"
        if not lyrics_path.is_file() or not lyrics_path.read_text(encoding="utf-8").strip():
            raise ValueError("supplied lyrics are empty")
        artifact_dir = self.store.artifact_dir(record.id)
        decoded = artifact_dir / "decoded.wav"
        info = self.audio_tools.decode(source_files[0], decoded)
        if info.duration_seconds <= 0:
            raise ValueError("decoded audio duration must be positive")
        context.update(
            source=source_files[0], decoded=decoded, audio_info=info, lyrics_path=lyrics_path
        )

    def _separate(self, record: JobRecord, context: dict[str, Any]) -> None:
        vocal, accompaniment, warnings = self.separator.separate(
            context["decoded"], self.store.artifact_dir(record.id)
        )
        context.update(vocal=vocal, accompaniment=accompaniment)
        if not self.separator.production and not self.settings.allow_stub_artifacts:
            raise RuntimeError("stub separation is disabled by VIORA_ALLOW_STUB_ARTIFACTS")
        self._warn(record, StageName.SEPARATE, warnings)

    def _process_lyrics(self, record: JobRecord, context: dict[str, Any]) -> None:
        document = self.lyrics_processor.process(context["lyrics_path"].read_text(encoding="utf-8"))
        lyrics_path = self.store.artifact_path(record.id, "lyrics.json")
        _write_json(lyrics_path, document)
        context.update(lyrics=document, lyrics_json=lyrics_path)

    def _align(self, record: JobRecord, context: dict[str, Any]) -> None:
        info: AudioInfo = context["audio_info"]
        aligned, warnings = self.aligner.align(
            context["vocal"], context["lyrics"], info.duration_seconds
        )
        aligned_path = self.store.artifact_path(record.id, "aligned_lyrics.json")
        _write_json(aligned_path, aligned)
        context.update(aligned=aligned, aligned_json=aligned_path)
        if not self.aligner.production and not self.settings.allow_stub_artifacts:
            raise RuntimeError("stub alignment is disabled by VIORA_ALLOW_STUB_ARTIFACTS")
        self._warn(record, StageName.ALIGN, warnings)

    def _extract_pitch(self, record: JobRecord, context: dict[str, Any]) -> None:
        info: AudioInfo = context["audio_info"]
        frames, warnings = self.pitch_extractor.extract(context["vocal"], info.duration_seconds)
        pitch_path = self.store.artifact_path(record.id, "reference_pitch.json")
        _write_json(pitch_path, frames)
        context.update(pitch_frames=frames, pitch_json=pitch_path)
        if not self.pitch_extractor.production and not self.settings.allow_stub_artifacts:
            raise RuntimeError("stub pitch extraction is disabled by VIORA_ALLOW_STUB_ARTIFACTS")
        self._warn(record, StageName.PITCH, warnings)

    def _collect_artifacts(self, record: JobRecord) -> list[Artifact]:
        artifacts: list[Artifact] = []
        for path in sorted(self.store.artifact_dir(record.id).iterdir()):
            if not path.is_file() or path.name in {"decoded.wav", "manifest.json"}:
                continue
            media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            artifacts.append(
                Artifact(
                    name=path.name,
                    media_type=media_type,
                    size_bytes=path.stat().st_size,
                    sha256=_sha256(path),
                )
            )
        return artifacts

    def _package(self, record: JobRecord, context: dict[str, Any]) -> None:
        artifacts = self._collect_artifacts(record)
        record.artifacts = artifacts
        info: AudioInfo = context["audio_info"]
        manifest = PackageManifest(
            job_id=record.id,
            title=record.title,
            artist=record.artist,
            duration_seconds=round(info.duration_seconds, 4),
            adapters={
                "separator": self.separator.adapter_name,
                "aligner": self.aligner.adapter_name,
                "pitch_extractor": self.pitch_extractor.adapter_name,
            },
            degraded=any(stage.degraded for stage in record.stages),
            warnings=record.warnings,
            artifacts=artifacts,
            metadata={
                "sample_rate": info.sample_rate,
                "channels": info.channels,
                "lyrics_lines": len(context["aligned"].lines),
            },
        )
        _write_json(self.store.artifact_path(record.id, "manifest.json"), manifest)
