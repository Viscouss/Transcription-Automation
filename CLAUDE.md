# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A transcription automation tool that converts audio/video recordings into timestamped Markdown transcripts using a **local Whisper model** (`faster-whisper`). No API key required. No file size limits.

**Key behavior:**
- Accepts any audio or video file as input
- Detects GPU availability at runtime: uses `large-v3` (float16) on CUDA GPU, `medium` (int8) on CPU
- Transcribes directly from the source file — no intermediate MP3 extraction or chunking
- Merges short Whisper segments into readable paragraph-sized blocks
- Outputs a `<source stem> raw transcript.md` file alongside the source file with `[HH:MM:SS]` timestamps

## Files

- `transcribe.py` — main script; run directly with a file path argument
- `requirements.txt` — pip dependencies (`faster-whisper`, `imageio-ffmpeg`, `python-dotenv`)
- `*.mp4` / `* raw transcript.md` — sample recordings and their transcripts

## Environment

- Python 3.14.3 (CPython)
- Virtual environment at `.venv/` (created with `virtualenv`)
- Activate: `.venv/Scripts/activate` (Windows)

## Running Python

Always use the virtual environment:

```bash
.venv/Scripts/python.exe script.py
```

Install packages into the venv:

```bash
.venv/Scripts/pip install <package>
```

## Running the transcriber

```bash
.venv/Scripts/python.exe transcribe.py "path/to/recording.mp4"
```

Output is written to `path/to/recording raw transcript.md`.

## Configuration

No API key is required. The script runs entirely locally.

On first run the Whisper model weights are downloaded from HuggingFace and cached in the default HuggingFace cache directory (`~/.cache/huggingface/`):
- GPU (CUDA) → `large-v3` (~3 GB)
- CPU only → `medium` (~1.5 GB)
