# Transcription Automation

A CLI tool that converts audio/video recordings into timestamped Markdown transcripts using a **local Whisper model** (via `faster-whisper`). No API key required. No file size limits.

---

## How It Works

1. **Input** — accepts any audio or video file path as an argument
2. **Model loading** — detects whether a CUDA GPU is available:
   - GPU present → loads `large-v3` (best quality, float16)
   - CPU only → loads `medium` (faster, int8 quantised)
3. **Transcription** — runs the model directly on the source file; faster-whisper handles audio decoding internally via ffmpeg
4. **Segment merging** — raw Whisper segments (often 2–4 words each) are merged into readable paragraph-sized blocks separated by natural pauses
5. **Output** — writes a Markdown file with `[HH:MM:SS]` timestamps alongside the source file

Models are downloaded from HuggingFace on first run and cached locally (~3 GB for `large-v3`, ~1.5 GB for `medium`).

---

## Project Structure

```
Transcription automation/
├── transcribe.py              # Main script — all logic lives here
├── requirements.txt           # pip dependencies
├── .venv/                     # Python virtual environment
└── .claude/
    └── commands/
        └── transcribe.md      # Claude Code /transcribe slash command
```

### `transcribe.py`

The entire pipeline in one file. Key functions:

| Function | Purpose |
|---|---|
| `format_timestamp(seconds)` | Converts a float (seconds) to `HH:MM:SS` string |
| `get_ffmpeg()` | Resolves the bundled ffmpeg binary path via `imageio-ffmpeg` |
| `load_model()` | Detects GPU availability and loads `large-v3` (GPU) or `medium` (CPU) |
| `transcribe_file(model, path)` | Runs the local Whisper model on the source file; returns `(start_time, text)` tuples |
| `merge_segments(segments, ...)` | Merges short Whisper segments into readable blocks; filters silence placeholders |
| `main()` | Entry point — wires everything together, writes the output `.md` file |

### `.claude/commands/transcribe.md`

A Claude Code slash command (`/transcribe`). When invoked inside Claude Code:

- Globs the project directory for all audio/video files (`*.mp3`, `*.mp4`, `*.wav`, `*.m4a`, `*.webm`, `*.ogg`)
- Accepts a natural-language argument to identify the recording (e.g., `/transcribe today`, `/transcribe April 7th`, `/transcribe 12-31`)
- Resolves date phrases against today's date to match filename prefixes
- Prompts for clarification if zero or multiple files match
- Runs `transcribe.py` via the Bash tool and reports the output path

---

## Output Format

Output is written to `<source stem> raw transcript.md` in the same directory as the source file.

```markdown
# Raw Transcript
**Source:** 2026-04-08 12-31-54.mp4
**Transcribed:** 2026-04-08

---

**[00:00:00]** First segment of speech here.

**[00:00:12]** Next segment continues here.
```

---

## Setup

### Prerequisites

- Python 3.14+ (CPython)
- No system ffmpeg required — `imageio-ffmpeg` bundles its own binary
- NVIDIA GPU with CUDA drivers recommended for best performance; CPU-only also works

### 1. Clone / open the project directory

```bash
cd "Transcription automation"
```

### 2. Create and activate a virtual environment

```bash
python -m virtualenv .venv
# Windows
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
.venv/Scripts/pip install -r requirements.txt
```

### 4. (GPU only) Install CUDA-enabled PyTorch / CTranslate2

If you have an NVIDIA GPU and want to use `large-v3`, ensure your CUDA drivers are up to date. `faster-whisper` will automatically use the GPU when CUDA is available — no extra configuration needed.

---

## Usage

### Direct CLI

```bash
.venv/Scripts/python.exe transcribe.py "path/to/recording.mp4"
```

Progress is printed to stderr (model loading, transcription status). On success, the output file path is printed to stdout.

### Via Claude Code slash command

Open Claude Code in the project directory and run:

```
/transcribe today
/transcribe "April 7th"
/transcribe 12-31
```

Claude will find the matching file, confirm it with you, then run the script.

---

## Dependencies

| Package | Version | Purpose |
|---|---|---|
| `faster-whisper` | `>=1.0.0` | Local Whisper inference via CTranslate2 |
| `imageio-ffmpeg` | `>=0.4.0` | Bundles ffmpeg binary; injected into PATH at runtime |
| `python-dotenv` | `>=1.0.0` | Retained for optional future env var use |

---

## Notes

- No OpenAI API key is needed — transcription runs entirely locally
- There is no file size limit; files of any length are transcribed in a single pass
- `vad_filter=True` is enabled, which uses a voice activity detection model to skip silent/noise segments automatically
- The script is tuned for Bulgarian meeting recordings; the `initial_prompt` hints at common English tech terms spoken with Bulgarian phonetics (e.g. "бекенд", "докер", "спринт")
- Progress lines (`GPU detected — loading large-v3 model...`, `Transcribing...`) go to stderr so they don't pollute the output path printed to stdout
