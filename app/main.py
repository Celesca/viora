from __future__ import annotations

import importlib.util
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import Settings
from .models import (
    Capability,
    CapabilityResponse,
    JobRecord,
    JobStatus,
    PackageManifest,
    ScoringRequest,
    ScoringResult,
)
from .services.pipeline import PreparationPipeline
from .services.scoring import calculate_reference_similarity
from .storage import JobNotFoundError, JobStore


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _safe_extension(filename: str | None) -> str:
    suffix = Path(filename or "audio.bin").suffix.lower()
    if suffix not in {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".mp4"}:
        return ".bin"
    return suffix


async def _save_upload(upload: UploadFile, destination: Path, limit_bytes: int) -> None:
    size = 0
    with destination.open("wb") as stream:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > limit_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"upload exceeds {limit_bytes // (1024 * 1024)} MB limit",
                )
            stream.write(chunk)
    if size == 0:
        raise HTTPException(status_code=422, detail="audio upload is empty")


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or Settings.from_env()
    store = JobStore(active_settings.data_dir)
    pipeline = PreparationPipeline(active_settings, store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for record in store.list():
            if record.status in {JobStatus.QUEUED, JobStatus.RUNNING}:
                record.status = JobStatus.FAILED
                record.error = "server restarted before the background job completed"
                store.save(record)
        yield

    app = FastAPI(
        title="VIORA Local AI Backend",
        version="0.1.0",
        description="Local preparation of user-authorized Thai karaoke packages.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = active_settings
    app.state.store = store
    app.state.pipeline = pipeline

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "viora-backend"}

    @app.get("/v1/capabilities", response_model=CapabilityResponse)
    async def capabilities() -> CapabilityResponse:
        ffmpeg_available = shutil.which(active_settings.ffmpeg_binary) is not None
        options = [
            Capability(
                name="source_separation",
                configured_adapter=active_settings.separator,
                available=active_settings.separator == "stub" or _module_available("demucs"),
                production=active_settings.separator == "demucs" and _module_available("demucs"),
                detail="Demucs two-stem separation"
                if active_settings.separator == "demucs"
                else "development stub",
            ),
            Capability(
                name="lyrics_alignment",
                configured_adapter=active_settings.aligner,
                available=active_settings.aligner == "stub" or _module_available("whisperx"),
                production=active_settings.aligner == "whisperx" and _module_available("whisperx"),
                detail="WhisperX monotonic Thai anchors"
                if active_settings.aligner == "whisperx"
                else "development stub",
            ),
            Capability(
                name="pitch_extraction",
                configured_adapter=active_settings.pitch_extractor,
                available=active_settings.pitch_extractor == "stub" or _module_available("librosa"),
                production=active_settings.pitch_extractor == "pyin"
                and _module_available("librosa"),
                detail="librosa pYIN contour"
                if active_settings.pitch_extractor == "pyin"
                else "development stub",
            ),
        ]
        return CapabilityResponse(ffmpeg_available=ffmpeg_available, capabilities=options)

    @app.post("/v1/jobs", response_model=JobRecord, status_code=status.HTTP_202_ACCEPTED)
    async def create_job(
        background_tasks: BackgroundTasks,
        audio: Annotated[UploadFile, File(description="User-authorized song file")],
        lyrics: Annotated[str, Form(min_length=1)],
        authorization_confirmed: Annotated[bool, Form()] = True,
        title: Annotated[str | None, Form()] = None,
        artist: Annotated[str | None, Form()] = None,
    ) -> JobRecord:
        if not authorization_confirmed:
            raise HTTPException(status_code=422, detail="authorization confirmation is required")
        record = store.create(
            original_filename=audio.filename or "audio",
            title=title,
            artist=artist,
            authorization_confirmed=authorization_confirmed,
        )
        input_dir = store.input_dir(record.id)
        source_path = input_dir / f"source{_safe_extension(audio.filename)}"
        try:
            await _save_upload(audio, source_path, active_settings.max_upload_mb * 1024 * 1024)
            (input_dir / "lyrics.txt").write_text(lyrics, encoding="utf-8")
        except Exception:
            shutil.rmtree(store.job_dir(record.id), ignore_errors=True)
            raise
        finally:
            await audio.close()
        background_tasks.add_task(pipeline.run, record.id)
        return record

    @app.get("/v1/jobs", response_model=list[JobRecord])
    async def list_jobs() -> list[JobRecord]:
        return store.list()

    @app.post("/v1/scoring/evaluate", response_model=ScoringResult)
    async def evaluate_scoring(request: ScoringRequest) -> ScoringResult:
        return calculate_reference_similarity(request)

    @app.get("/v1/jobs/{job_id}", response_model=JobRecord)
    async def get_job(job_id: str) -> JobRecord:
        try:
            return store.get(job_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="job not found") from exc

    @app.get("/v1/jobs/{job_id}/manifest", response_model=PackageManifest)
    async def get_manifest(job_id: str) -> PackageManifest:
        try:
            store.get(job_id)
            path = store.artifact_path(job_id, "manifest.json")
        except (JobNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="job not found") from exc
        if not path.is_file():
            raise HTTPException(status_code=409, detail="package manifest is not ready")
        return PackageManifest.model_validate_json(path.read_text(encoding="utf-8"))

    @app.get("/v1/jobs/{job_id}/artifacts/{artifact_name}")
    async def get_artifact(job_id: str, artifact_name: str) -> FileResponse:
        try:
            record = store.get(job_id)
            path = store.artifact_path(job_id, artifact_name)
        except (JobNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="artifact not found") from exc
        artifact = next((item for item in record.artifacts if item.name == artifact_name), None)
        if artifact is None or not path.is_file():
            raise HTTPException(status_code=404, detail="artifact not found")
        return FileResponse(path, media_type=artifact.media_type, filename=artifact.name)

    return app


app = create_app()
