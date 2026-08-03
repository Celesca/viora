# VIORA backend

FastAPI implementation of the local-first AI preparation pipeline described in
the VIORA paper:

1. decode and validate a user-provided song;
2. separate reference vocal and accompaniment;
3. normalize and syllabify supplied Thai lyrics;
4. align lyric units to the reference vocal;
5. extract a reference F0 contour; and
6. write a reproducible local karaoke package.

The service defaults to `stub` AI adapters. This makes the API runnable on a
development computer without downloading large checkpoints. Set explicit
adapters to use installed production models.

## Run locally

```bash
cd viora
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev,audio,thai]'
uvicorn app.main:app --reload
```

For real separation, install `.[separation]` and set:

```bash
export VIORA_SEPARATOR=demucs
```

For coarse WhisperX lyric anchoring, install `.[alignment]` and set:

```bash
export VIORA_ALIGNER=whisperx
export VIORA_WHISPER_MODEL=large-v3
```

WhisperX does not ship a default Thai forced-alignment checkpoint. VIORA uses
Whisper segments as monotonic anchors and preserves the supplied lyric. A Thai
CTC/phoneme aligner can be added behind the same `LyricsAligner` protocol.

## API

- `GET /health`
- `GET /v1/capabilities`
- `POST /v1/jobs` (`multipart/form-data`: `audio`, `lyrics`, optional metadata)
- `GET /v1/jobs`
- `GET /v1/jobs/{job_id}`
- `GET /v1/jobs/{job_id}/manifest`
- `GET /v1/jobs/{job_id}/artifacts/{artifact_name}`
- `POST /v1/scoring/evaluate` (timed reference and microphone pitch frames)

Example:

```bash
curl -X POST http://127.0.0.1:8000/v1/jobs \
  -F 'audio=@song.mp3' \
  -F 'lyrics=เนื้อเพลงบรรทัดแรก\nเนื้อเพลงบรรทัดที่สอง' \
  -F 'title=My song' \
  -F 'artist=My artist'
```

Jobs and generated artifacts are stored under `VIORA_DATA_DIR` (default:
`./data`). Files are never uploaded by the backend.

## Important scope

- The user-supplied lyric is authoritative. ASR is used only for timing anchors.
- The scoring endpoint implements the paper's pitch, voiced-region rhythm,
  coverage, and weighted aggregate. A real-time client should send pitch frames
  in short windows and describe the result as *reference similarity*, not
  general singing ability. Raw microphone audio does not need to be retained.
- The caller is responsible for ensuring authorization to process the audio and
  lyrics. This backend does not download media, bypass access controls, or
  redistribute generated stems.
