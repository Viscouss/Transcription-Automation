# Transcription Tool Upgrade Plan

Three features to add to `transcribe.py`, all automatic after every run:

1. **Real-name speaker labels** via voice enrollment
2. **Calendar-based filenames** from Google Calendar event titles
3. **Google Drive upload** — transcripts always, videos on-demand

All three must fail independently: diarization failure still produces a transcript; calendar failure keeps the timestamp filename; upload failure keeps everything local.

---

## Prerequisites (do these before running the upgrade)

### 1. Hugging Face access for speaker diarization

1. Create a Hugging Face account at https://huggingface.co and generate a read token (Settings → Access Tokens).
2. Visit https://huggingface.co/pyannote/speaker-diarization-3.1 → click **Agree and access repository**.
3. Visit https://huggingface.co/pyannote/segmentation-3.0 → click **Agree and access repository**.
4. Keep the HF token handy — it goes into `.env` as `HF_TOKEN`.

### 2. Google Cloud project for Calendar + Drive

1. Go to https://console.cloud.google.com/ → create a new project (e.g. "Transcription Automation").
2. Enable **Google Calendar API** and **Google Drive API** on that project.
3. Configure OAuth consent screen (External, add your email as a test user).
4. Create credentials → **OAuth client ID** → application type **Desktop app**.
5. Download the JSON → save as `credentials.json` in the project root.
6. Create a target folder in Google Drive for transcripts → open it → copy the folder ID from the URL (`https://drive.google.com/drive/folders/<FOLDER_ID>`). This goes into `.env` as `GDRIVE_FOLDER_ID`.

### 3. CUDA torch (only if you have an NVIDIA GPU)

Install CUDA-enabled torch **before** `pip install -r requirements.txt`, otherwise pip will pull the CPU-only wheel:

```
.venv/Scripts/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
```

CPU-only? Skip this — torch will be installed by `requirements.txt`.

### 4. Voice enrollment clips

Record a 10–30 second clip per person you want labeled. Any format ffmpeg can decode (`.wav`, `.mp3`, `.mp4`, `.m4a`). Put them anywhere — you'll feed them to `enroll.py` once.

---

## Architecture

Split the monolithic `transcribe.py` into a package of independent modules. Each stage is wrapped in try/except in the pipeline, so any one can fail without killing the others.

```
Transcription automation\
├── transcribe.py         # CLI + pipeline orchestration
├── whisper_core.py       # extracted: load_model, transcribe_file, merge_segments
├── diarize.py            # pyannote diarization + speaker ID via enrolled embeddings
├── enroll.py             # CLI: enroll.py "Name" <clip>  |  --list  |  --remove
├── calendar_sync.py      # Google Calendar event lookup + rename + header rewrite
├── drive_upload.py       # resumable video upload, simple transcript upload
├── google_auth.py        # shared OAuth helper (single token.json, multiple scopes)
├── media_utils.py        # ffmpeg duration, Windows filename sanitization
├── credentials.json      # Google OAuth client (user-provided, gitignored)
├── token.json            # OAuth token cache (generated, gitignored)
└── speakers\
    ├── alice.wav         # reference clip (5–60s)
    └── alice.npy         # cached 512-d pyannote embedding
```

### Pipeline (`transcribe.py main()`)

```
1. parse args, load .env, ensure ffmpeg on PATH, load whisper model
2. whisper_segs = transcribe_file(...)                  # now returns (start, end, text)
3. [--no-diarize?] diar = diarize_and_label(path, load_enrolled())
                   segs = assign_speakers(whisper_segs, diar)
4. blocks = merge_segments(segs)                        # speaker-aware breaking
5. write transcript to "{stem} raw transcript.md"
6. [--no-rename?] event = find_matching_event(start, duration)
                  if event: rename .mkv + .md, rewrite **Source:**, add **Meeting:**/**Recorded:**
7. [--no-upload?] upload transcript; if --upload-video also upload video (resumable)
```

Hard fail only on whisper. Every other stage logs and continues.

---

## Feature 1 — Speaker diarization with real names

**Library:** `pyannote.audio` 3.1 for both diarization (`pyannote/speaker-diarization-3.1`) and embeddings. Single library, single HF auth, single torch install. Do not add speechbrain.

**Dependency cost:** pyannote pulls `torch` (~200 MB CPU / ~2 GB CUDA), `torchaudio`, `scipy`.

**HF gate (one-time):** see Prerequisites step 1. On 401, `diarize.py` logs a clear instruction and returns empty (transcript still produced without speakers).

**Enrollment:** `enroll.py "Alice" clip.wav` computes a 512-d pyannote embedding on the first 30s of the clip and caches it as `speakers/Alice.npy`. Validates clip length 5–60s. At transcribe time, `diarize.py` loads all `*.npy` into `{name: embedding}`.

**Identification flow** in `diarize_and_label(path, enrolled) -> [(start, end, label)]`:
1. Run diarization pipeline → clusters `SPEAKER_00`, `SPEAKER_01`, ...
2. Per cluster: compute centroid embedding (mean of per-segment embeddings, L2-normalized).
3. Cosine similarity vs every enrolled embedding. If max > `SPEAKER_MATCH_THRESHOLD` (default 0.5), assign that name. Else `Speaker N`.
4. Collision guard: if two clusters both best-match "Alice", keep the higher score; demote the other to `Speaker N`.
5. Log top-3 similarity scores per cluster to stderr to aid threshold tuning.

**Integrating with Whisper output:**
- Modify `transcribe_file` in `whisper_core.py` to return `(start, end, text)` (faster-whisper segments already have `.end`).
- Add `assign_speakers(whisper_segs, diar_segs)` — for each Whisper segment, pick the diarization interval with largest overlap; carry forward previous speaker on gaps.
- Update `merge_segments` to break on speaker change in addition to gap/length:
  ```
  should_break = gap_too_large or block_too_long or is_silence or speaker_changed
  ```
- Output format:
  ```
  **[00:01:23] Alice:** Yeah, so the API was returning 500s last night.

  **[00:01:30] Bob:** Right, I saw that too.
  ```
  Degrades cleanly to current `**[HH:MM:SS]** text` when diarization disabled/failed.

**If `speakers/` is empty:** still run diarization, label with `Speaker 1/2/3`. Turn-taking is useful even without names.

---

## Feature 2 — Calendar-based rename

**Auth:** reuse the OAuth client from Drive (same Google Cloud project, enable both APIs, single `credentials.json`, single `token.json`). Scopes:
- `https://www.googleapis.com/auth/calendar.events.readonly`
- `https://www.googleapis.com/auth/drive.file`

**Timezone:** filename `YYYY-MM-DD HH-MM-SS` parses as naive local; attach `ZoneInfo("Europe/Sofia")` (overridable via `CALENDAR_TIMEZONE`). Use stdlib `zoneinfo`. Convert to RFC3339 for Calendar API via `.isoformat()`.

**Duration:** `media_utils.get_duration_seconds(path)` runs the bundled ffmpeg (`imageio_ffmpeg.get_ffmpeg_exe()`) with `-i <file>` and parses the `Duration:` line from stderr. Avoids assuming ffprobe is present.

**Match strategy** in `find_matching_event(start_local, duration_sec) -> Optional[Event]`:
1. Query `events.list` with `timeMin = start - 15min`, `timeMax = start + duration + 15min`, `singleEvents=True`.
2. Drop all-day events (`date` instead of `dateTime`).
3. Compute overlap in seconds with `[start, start+duration]`. Drop events with overlap < 60s.
4. Pick largest overlap; tie-break by closest start time.
5. Return `None` if nothing survives — caller skips rename, keeps timestamp filename.

**Filename derivation:** `{YYYY-MM-DD} {Sanitized Title}.mkv`. Sanitize by stripping Windows-illegal chars `<>:"/\|?*`, collapsing whitespace, trimming trailing dots/spaces, truncating to 180 chars. Collision: append ` (2)`, ` (3)`.

**Rename operation** in `rename_artifacts(source, transcript, new_base)`:
1. Rename video first (so if it fails, state is unchanged).
2. Rename transcript.
3. Rewrite the markdown header to add two fields and update the source:
   ```
   **Source:** 2026-04-21 Sprint Review.mkv
   **Meeting:** Sprint Review
   **Recorded:** 2026-04-21 10:57 Europe/Sofia
   **Transcribed:** 2026-04-21
   ```
   This keeps the original timestamp in the file even when the filename loses it.

**Multi-event tie-breaker:** highest overlap wins silently. No prompt — preserves the "one command does everything" promise. User can `--no-rename` for manual control.

---

## Feature 3 — Google Drive upload

**Scope:** `https://www.googleapis.com/auth/drive.file` (app-created-files only — least privilege, avoids OAuth verification hassle later).

**Target folder:** `GDRIVE_FOLDER_ID` in `.env` (copied from Drive URL once). If unset, upload to root with a warning.

**Transcript upload:** `MediaFileUpload(mime="text/markdown", resumable=False)`. Small files, fast.

**Video upload (`--upload-video`):** `MediaFileUpload(resumable=True, chunksize=50 MB)`, loop over `request.next_chunk()`, print `%` progress to stderr. Mime types: `video/x-matroska` for `.mkv`, `video/mp4` for `.mp4`.

**Failure handling:** catch `googleapiclient.errors.HttpError` and `google.auth.exceptions.TransportError`. Log, continue, exit 0. Transcript-on-disk is the success artifact — never lose local files to a network blip.

---

## CLI surface

```
transcribe.py <path> [--upload-video] [--no-upload] [--no-rename] [--no-diarize]
```

Positional `path` stays first, so existing invocations still work. All flags are opt-out except `--upload-video` which is opt-in.

---

## `requirements.txt` additions

```
# existing
faster-whisper>=1.0.0
imageio-ffmpeg>=0.4.0
python-dotenv>=1.0.0

# diarization
pyannote.audio>=3.1.0
torch>=2.0
torchaudio>=2.0

# google integrations
google-auth>=2.0
google-auth-oauthlib>=1.0
google-api-python-client>=2.0
```

For CUDA torch on Windows, see Prerequisites step 3 — install torch from the CUDA index **before** `pip install -r requirements.txt`.

---

## `.env` additions

```
HF_TOKEN=hf_xxx
GDRIVE_FOLDER_ID=1AbC...
GOOGLE_CREDENTIALS_PATH=credentials.json
GOOGLE_TOKEN_PATH=token.json
SPEAKERS_DIR=speakers
CALENDAR_TIMEZONE=Europe/Sofia
SPEAKER_MATCH_THRESHOLD=0.5
```

All have defaults in code; only `HF_TOKEN` and `GDRIVE_FOLDER_ID` are practically required.

---

## Apply-the-upgrade checklist

Run in this order:

1. Complete all four Prerequisites above.
2. `.venv/Scripts/pip install -r requirements.txt` (after the CUDA-torch step if applicable).
3. Populate `.env` with the seven new keys.
4. Run `transcribe.py` once on any small file — browser opens for Google consent; `token.json` caches the result.
5. For each participant: `.venv/Scripts/python.exe enroll.py "Name" path/to/clip.wav`.
6. Verify end-to-end (see next section).

---

## Verification

Progressive, smallest-file-first:

1. **Refactor smoke test:** after extracting `whisper_core.py`, run `transcribe.py "2026-04-08 12-31-54.mp4" --no-diarize --no-rename --no-upload`. Confirm output matches the existing transcript.
2. **Diarization:** enroll one clip of your own voice, run on the same 12 MB file with `--no-rename --no-upload`. Expect all blocks labeled with your name. Then run on `Sprint Review 09 04 2026.mp4` (multi-speaker, has a reference transcript) and eyeball that speaker changes align with topic shifts.
3. **Calendar rename:** create a test event in Google Calendar covering a recording's time, run `transcribe.py` on that file. Confirm `.mkv` + `.md` renamed and header rewritten. Delete event; run on another file; confirm silent fallback.
4. **Drive upload:** default run → transcript appears in Drive folder, video does not. `--upload-video` → video uploads with stderr progress. Disconnect network → exit 0, transcript on disk, clear error logged.
5. **Full flow real test:** `2026-04-21 10-57-22.mkv` — 1.8 GB, has existing reference transcript for A/B comparison.

---

## Critical files

- `transcribe.py` — reduced to argparse + pipeline orchestration
- `whisper_core.py` (new) — extracted from current `transcribe.py`; `transcribe_file` now returns `(start, end, text)`; `merge_segments` breaks on speaker change
- `diarize.py` (new) — pyannote pipeline, embedding match against `speakers/*.npy`, `assign_speakers()`
- `enroll.py` (new) — enrollment CLI with `--list`/`--remove`
- `calendar_sync.py` (new) — event lookup, rename, markdown header rewrite
- `drive_upload.py` (new) — resumable video, simple transcript
- `google_auth.py` (new) — single OAuth helper, scope-aware token refresh
- `media_utils.py` (new) — ffmpeg duration probe, filename sanitizer
- `requirements.txt` — six new deps
- `.env` — seven new vars

---

## Open items to confirm when implementing

- **Sensitive meeting titles in filenames.** Calendar event titles become filenames and travel to Drive. Interview titles, 1:1s, etc. may be sensitive. If this matters, add a `CALENDAR_TITLE_ALLOWLIST` or require confirmation before the first rename of a given title pattern. Default proposed: no filter.
- **Empty `speakers/` behavior.** Proposed: still run diarization with `Speaker 1/2/3` labels (turn-taking is useful). Alternative: skip diarization entirely.
- **Speaker match threshold.** 0.5 is the pyannote convention; expose via `.env` and log top-3 similarities to make tuning easy after first real use.
- **OpenAI key in `.env`.** The current `.env` contains an `OPENAI_API_KEY` unused by any code in this project. Recommend rotating it at platform.openai.com and removing it from `.env` as general hygiene.
