# youtube-to-text (markdown-first)

Minimal CLI that turns a YouTube link into a concise markdown summary. Captions only, no video download.

## What it does

- Fetches captions from YouTube (no API key required)
- Distills the transcript into a short summary + key points
- Outputs a single markdown file
- Optional: append full transcript

## Quickstart

```bash
python3.10 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python clean_podcast.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

Output: `./.outputs/<video-title>.md`

## Using Gemini (better distillation)

Set a Google AI API key to get higher‑quality summaries (requires Python 3.10+):

```bash
export GOOGLE_API_KEY=your_key
python clean_podcast.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

You can also put `GOOGLE_API_KEY=your_key` in a local `.env` file.

Gemini is required; the command will error if the key is missing.

## Options

```bash
python clean_podcast.py URL \
  --include-transcript \
  --summary-sentences 5 \
  --key-points 7 \
  --model gemini-2.5-flash \
  --output ./my-notes.md
```

## Notes

- Works only for videos with captions available.
- Requires `yt-dlp` (installed via `pip install -r requirements.txt`).
- Summaries are produced by Gemini; a key is required.

## License

MIT
