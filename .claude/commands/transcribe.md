Your job is to transcribe an audio or video recording from this project directory.

Today's date is: !`date +%Y-%m-%d`

## Step 1 — Find all recordings

Here are the audio/video recordings currently in the project directory (injected at invocation time):

!`find . -maxdepth 1 -type f \( -name "*.mp3" -o -name "*.mp4" -o -name "*.wav" -o -name "*.m4a" -o -name "*.webm" -o -name "*.ogg" \) 2>/dev/null | sort`

If the list above is empty, tell the user no recordings were found and stop.

## Step 2 — Resolve the user's request

The user's input (if any) is: $ARGUMENTS

If $ARGUMENTS is empty, ask the user which recording they want to transcribe and list the available files.

If $ARGUMENTS is provided, parse natural-language date phrases ("yesterday", "last Tuesday", "this morning", "today", a specific date like "April 7th") by resolving them against today's date shown above. Match the resolved YYYY-MM-DD date against the filename prefix.

Also accept partial filename matches (e.g. "12-31" matches "2026-04-08 12-31-54.mp4").

## Step 3 — Handle match results

- **Zero matches** → Tell the user no recording matched their description. List all available recordings and stop.
- **Multiple matches** → List the matching files (numbered) and ask the user to pick one before continuing.
- **Exactly one match** → Confirm the file with the user (show the filename), then proceed.

## Step 4 — Run the transcription script

Once a single file is confirmed, run:

```
.venv/Scripts/python.exe transcribe.py "<absolute path to file>"
```

using the Bash tool. Wait for it to complete.

## Step 5 — Report the result

If the script exits successfully (prints an output path), tell the user the transcript has been saved and show the output file path.

If the script fails, show the error output and stop.
