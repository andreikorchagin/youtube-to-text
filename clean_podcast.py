#!/usr/bin/env python3
"""
YouTube to Markdown
Fetches YouTube captions and distills them into concise markdown.
"""

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List
import urllib.request

import certifi

ENV_FILE = Path(__file__).parent / ".env"


def load_env_file() -> None:
    """Load key=value pairs from a local .env file into the environment."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def extract_video_id(url: str) -> str:
    """Extract video ID from various YouTube URL formats."""
    patterns = [
        r"(?:v=|/v/|youtu\.be/)([a-zA-Z0-9_-]{11})",
        r"(?:embed/)([a-zA-Z0-9_-]{11})",
        r"^([a-zA-Z0-9_-]{11})$",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    raise ValueError(f"Could not extract video ID from URL: {url}")


def get_video_info(url: str) -> dict:
    """Fetch video title and ID using the oEmbed endpoint (no auth required)."""
    video_id = extract_video_id(url)
    oembed_url = (
        "https://www.youtube.com/oembed"
        f"?url=https://www.youtube.com/watch?v={video_id}&format=json"
    )
    try:
        ssl_context = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(oembed_url, context=ssl_context) as response:
            data = json.loads(response.read().decode())
            return {"title": data.get("title", "Unknown Title"), "id": video_id}
    except Exception as exc:
        raise RuntimeError(f"Failed to get video info: {exc}")


def fetch_transcript_segments(url: str) -> List[str]:
    """Fetch transcript segments using yt-dlp auto subtitles."""
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            result = subprocess.run(
                [
                    "yt-dlp",
                    "--write-auto-sub",
                    "--sub-lang",
                    "en",
                    "--skip-download",
                    "--sub-format",
                    "vtt",
                    "-o",
                    f"{tmpdir}/%(id)s.%(ext)s",
                    url,
                ],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("yt-dlp not found. Install it and try again.") from exc

        if result.returncode != 0:
            raise RuntimeError(f"Failed to extract transcript: {result.stderr}")

        vtt_files = list(Path(tmpdir).glob("*.vtt"))
        if not vtt_files:
            raise RuntimeError("No transcript found for this video")

        with open(vtt_files[0], "r", encoding="utf-8") as handle:
            content = handle.read()

        return parse_vtt_lines(content)


def parse_vtt_lines(vtt_content: str) -> List[str]:
    """Parse VTT file and return cleaned text lines."""
    lines = vtt_content.split("\n")
    text_lines = []
    seen_lines = set()

    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith("WEBVTT"):
            continue
        if line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if re.match(r"^\d{2}:\d{2}", line):
            continue
        if re.match(r"^[\d\-:.\s>]+$", line):
            continue

        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"&nbsp;", " ", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if line in seen_lines:
            continue
        seen_lines.add(line)
        text_lines.append(line)

    return text_lines


def segments_to_paragraphs(segments: Iterable[str], max_words: int = 120) -> List[str]:
    """Group transcript segments into readable paragraphs."""
    paragraphs = []
    current: List[str] = []
    word_count = 0

    for segment in segments:
        words = segment.split()
        if not words:
            continue
        if word_count + len(words) > max_words and current:
            paragraphs.append(" ".join(current))
            current = words
            word_count = len(words)
        else:
            current.extend(words)
            word_count += len(words)

    if current:
        paragraphs.append(" ".join(current))

    return paragraphs




def distill_with_gemini(
    transcript: str,
    video_title: str,
    api_key: str,
    model: str,
    summary_sentences: int,
    key_points: int,
) -> str:
    from google import genai

    prompt = f"""You are distilling a YouTube transcript into a concise markdown summary.

Return ONLY markdown with exactly this structure:
## Summary
<one paragraph, {summary_sentences} sentences max>

## Key Points
- {key_points} bullet points max

Constraints:
- Focus on the most important ideas and decisions.
- Avoid filler and repetition.
- Do not include timestamps.
- Do not include the full transcript.

Video title: {video_title}

TRANSCRIPT:
{transcript}
"""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=prompt,
    )
    return response.text.strip()


def sanitize_filename(title: str) -> str:
    """Convert video title to a safe filename."""
    safe = re.sub(r'[<>:"/\\|?*]', "", title)
    safe = re.sub(r"\s+", "_", safe)
    return safe[:100]


def build_markdown(
    title: str,
    url: str,
    distilled_md: str,
    transcript_paragraphs: Iterable[str] = (),
    include_transcript: bool = False,
) -> str:
    markdown = f"# {title}\n\nSource: {url}\n\n{distilled_md}\n"

    if include_transcript:
        transcript_md = "\n\n".join(transcript_paragraphs).strip()
        markdown += "\n\n## Transcript\n\n" + transcript_md

    return markdown.strip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch YouTube captions and distill them into markdown"
    )
    parser.add_argument("url", help="YouTube URL or 11-char video ID")
    parser.add_argument(
        "-o", "--output",
        help="Output file path (default: ./.outputs/<video-title>.md)",
    )
    parser.add_argument(
        "--api-key",
        help="Google AI API key (or set GOOGLE_API_KEY env var)",
    )
    parser.add_argument(
        "--model",
        default="gemini-2.5-flash",
        help="Gemini model name (default: gemini-2.5-flash)",
    )
    parser.add_argument(
        "--include-transcript",
        action="store_true",
        help="Append the full transcript to the markdown",
    )
    parser.add_argument(
        "--summary-sentences",
        type=int,
        default=5,
        help="Max sentences in the summary (default: 5)",
    )
    parser.add_argument(
        "--key-points",
        type=int,
        default=7,
        help="Max bullet points (default: 7)",
    )

    args = parser.parse_args()

    try:
        load_env_file()
        print("Getting video info...")
        info = get_video_info(args.url)
        print(f"Video: {info['title']}")

        print("Fetching transcript...")
        segments = fetch_transcript_segments(args.url)
        paragraphs = segments_to_paragraphs(segments)
        transcript_text = " ".join(paragraphs).strip()

        api_key = args.api_key or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY is required for summarization")

        print("Distilling transcript with Gemini...")
        distilled_md = distill_with_gemini(
            transcript_text,
            info["title"],
            api_key,
            args.model,
            args.summary_sentences,
            args.key_points,
        )

        if args.output:
            output_path = Path(args.output)
        else:
            filename = f"{sanitize_filename(info['title'])}.md"
            output_path = Path.cwd() / ".outputs" / filename

        output_path.parent.mkdir(parents=True, exist_ok=True)

        markdown = build_markdown(
            info["title"],
            args.url,
            distilled_md,
            transcript_paragraphs=paragraphs,
            include_transcript=args.include_transcript,
        )

        with open(output_path, "w", encoding="utf-8") as handle:
            handle.write(markdown)

        print(f"\nSaved to: {output_path}")

    except Exception as exc:
        print(f"Error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
