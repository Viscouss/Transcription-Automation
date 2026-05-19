# Transcribes any audio/video file to a timestamped Markdown file using a local Whisper model.
# Run: .venv/Scripts/python.exe transcribe.py "path/to/recording.mp4"

import sys
import os
from pathlib import Path
from datetime import datetime


def format_timestamp(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _add_nvidia_dll_paths():
    # nvidia-cublas-cu12 and similar PyPI packages install DLLs under
    # site-packages/nvidia/*/bin/ but don't add themselves to PATH.
    # ctranslate2 needs cublas64_12.dll on PATH before any CUDA call.
    import site
    for site_dir in site.getsitepackages():
        nvidia_dir = Path(site_dir) / "nvidia"
        if nvidia_dir.is_dir():
            for pkg in nvidia_dir.iterdir():
                bin_dir = pkg / "bin"
                if bin_dir.is_dir():
                    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")

_add_nvidia_dll_paths()


def get_ffmpeg():
    # Uses the ffmpeg binary bundled with imageio-ffmpeg so no system install is needed.
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def load_model():
    # Picks the best model for the available hardware:
    #   GPU (CUDA) → large-v3 for highest accuracy
    #   CPU only   → medium for acceptable speed
    # Models are downloaded from HuggingFace on first run and cached locally.
    import ctranslate2
    from faster_whisper import WhisperModel

    if ctranslate2.get_cuda_device_count() > 0:
        print("GPU detected — loading large-v3 model...", file=sys.stderr)
        return WhisperModel("large-v3", device="cuda", compute_type="float16")
    else:
        print("No GPU — loading medium model on CPU...", file=sys.stderr)
        return WhisperModel("medium", device="cpu", compute_type="int8")


def load_cpu_model():
    from faster_whisper import WhisperModel
    print("Falling back to CPU medium model...", file=sys.stderr)
    return WhisperModel("medium", device="cpu", compute_type="int8")


def transcribe_file(model, path):
    # initial_prompt steers Whisper toward Bulgarian tech vocabulary and correct
    # spelling of English terms spoken with Bulgarian phonetics (e.g. "бекенд", "докер").
    # vad_filter skips silent/noise segments before they even reach the model.
    segments, _ = model.transcribe(
        str(path),
        language="bg",
        initial_prompt="Среща на технически екип, разговор на български, няколко участника. Внимавай за ползване на думи на английски изговорени на български като API=АПИ, backend=бекенд, dashboard=дашборд, docker=докер, monitoring=мониторинг, sprint=спринт",
        vad_filter=True,
    )
    return [(seg.start, seg.text.strip()) for seg in segments]


def merge_segments(segments, gap_threshold=4.0, max_chars=250):
    """
    Merge short consecutive Whisper segments into readable paragraph-sized blocks.

    Whisper returns very granular segments — sometimes just 2-4 words every 2 seconds.
    Writing each one on its own line produces hundreds of tiny fragments. This function
    groups them into natural-feeling blocks of speech.

    A new block starts when:
    - gap_threshold (default 4s): silence between segments signals a natural pause.
      Lower this (e.g. 2.0) for fast back-and-forth; raise it (e.g. 6.0) for monologue.
    - max_chars (default 250): block won't grow beyond this regardless of pauses.
    - A "..." segment appears (Whisper's noise placeholder) — these are filtered out.
    """

    if not segments:
        return []

    merged = []
    block_start = segments[0][0]
    block_texts = [segments[0][1]]

    for i in range(1, len(segments)):
        curr_start, curr_text = segments[i]
        prev_start = segments[i - 1][0]

        gap = curr_start - prev_start
        accumulated = " ".join(block_texts)

        is_silence = curr_text.strip() == "..."
        block_is_silence = accumulated.strip() == "..."
        gap_too_large = gap > gap_threshold
        block_too_long = len(accumulated) + 1 + len(curr_text) > max_chars

        should_break = gap_too_large or block_too_long or is_silence or block_is_silence

        if should_break:
            if accumulated.strip() != "...":
                merged.append((block_start, accumulated))
            block_start = curr_start
            block_texts = [curr_text]
        else:
            block_texts.append(curr_text)

    final_text = " ".join(block_texts)
    if final_text.strip() != "...":
        merged.append((block_start, final_text))

    return merged


def main():
    if len(sys.argv) < 2:
        print("Usage: transcribe.py <audio/video file>", file=sys.stderr)
        sys.exit(1)

    source = Path(sys.argv[1])
    if not source.exists():
        print(f"Error: file not found: {source}", file=sys.stderr)
        sys.exit(1)

    # Inject the bundled ffmpeg into PATH so faster-whisper can find it for audio decoding.
    ffmpeg_dir = str(Path(get_ffmpeg()).parent)
    os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

    model = load_model()

    print("Transcribing...", file=sys.stderr)
    try:
        segments = transcribe_file(model, source)
    except RuntimeError as e:
        if "cublas" in str(e).lower() or "cuda" in str(e).lower():
            print(f"GPU error: {e}", file=sys.stderr)
            print("Hint: install cublas with: .venv/Scripts/pip install nvidia-cublas-cu12", file=sys.stderr)
            model = load_cpu_model()
            segments = transcribe_file(model, source)
        else:
            raise

    print("Merging segments...", file=sys.stderr)
    segments = merge_segments(segments)

    # Build the Markdown output.
    today = datetime.now().strftime("%Y-%m-%d")
    lines = [
        "# Raw Transcript",
        f"**Source:** {source.name}",
        f"**Transcribed:** {today}",
        "",
        "---",
        "",
    ]
    for start, text in segments:
        ts = format_timestamp(start)
        lines.append(f"**[{ts}]** {text}")
        lines.append("")

    output_path = source.parent / f"{source.stem} raw transcript.md"
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(str(output_path))


if __name__ == "__main__":
    main()
