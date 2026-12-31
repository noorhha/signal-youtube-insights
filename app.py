"""Local Flask dashboard for the existing YouTube summary pipeline."""

import hashlib
import os
import re
import threading
import time
import uuid
import requests

from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, jsonify, render_template, request
from youtube_transcript_api import YouTubeTranscriptApi

BASE = Path(__file__).resolve().parent
os.chdir(BASE)

import main as pipeline

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250_000

worker = ThreadPoolExecutor(max_workers=1)
jobs = {}
lock = threading.Lock()

pipeline.init_cache()

USD_TO_AED = 3.6725


class PipelineError(Exception):
    pass


# ---------------- TRANSCRIPT VALIDATION ----------------

def usable_speech(segments):

    if not isinstance(segments, list) or not segments:
        return False

    cues = re.compile(
        r"\[(?:music|applause|laughter|silence|noise|inaudible|موسيقى|تصفيق|ضحك|صمت)[^\]]*\]"
        r"|\((?:music|applause|laughter|silence|noise|inaudible|موسيقى|تصفيق|ضحك|صمت)[^)]*\)",
        re.IGNORECASE
    )

    for segment in segments:

        if not isinstance(segment, dict):
            continue

        cleaned = cues.sub(
            "", str(segment.get("text", ""))
        ).strip(" ♪♫.?!،؛:–-")

        if re.search(r"[^\W\d_]", cleaned, flags=re.UNICODE):
            return True

    return False


# ---------------- MANUAL TRANSCRIPT ----------------

def parse_manual(text):

    if len(text) > 45000:
        raise PipelineError(
            "Keep pasted transcripts under 45,000 characters."
        )

    segments = []

    pattern = re.compile(
        r"^\[(\d{1,3}):(\d{2})(?::(\d{2}))?\]\s*(.+)$"
    )

    for line in text.splitlines():

        if not line.strip():
            continue

        match = pattern.match(line.strip())

        if not match:
            raise PipelineError(
                "Each line must start with [MM:SS] or [HH:MM:SS]."
            )

        first, second, third, content = match.groups()

        if third is None:

            if int(second) >= 60:
                raise PipelineError(
                    "Seconds must be between 00 and 59."
                )

            seconds = int(first) * 60 + int(second)

        else:

            if int(second) >= 60 or int(third) >= 60:
                raise PipelineError(
                    "Minutes and seconds must be between 00 and 59."
                )

            seconds = (
                int(first) * 3600
                + int(second) * 60
                + int(third)
            )

        if segments and seconds < segments[-1]["start"]:
            raise PipelineError(
                "Transcript timestamps must be in chronological order."
            )

        segments.append({
            "text": content.strip(),
            "start": float(seconds),
            "duration": 0.0
        })

    for index in range(len(segments) - 1):

        segments[index]["duration"] = (
            segments[index + 1]["start"]
            - segments[index]["start"]
        )

    if not usable_speech(segments):
        raise PipelineError(
            "No usable spoken text was found in the transcript."
        )

    return segments


# ---------------- API COST TRACKING ----------------

def usage_snapshot(cached=False):

    usage = {} if cached else dict(pipeline.RUN_USAGE)

    groq = (
        usage.get("groq_input_tokens", 0)
        * pipeline.GROQ_INPUT_USD_PER_MILLION

        + usage.get("groq_output_tokens", 0)
        * pipeline.GROQ_OUTPUT_USD_PER_MILLION

    ) / 1_000_000

    supadata = (
        usage.get("supadata_credits", 0)
        * pipeline.SUPADATA_USD_PER_CREDIT
    )

    return {
        "usd": groq + supadata,
        "aed": (groq + supadata) * USD_TO_AED,
        "groq_requests": usage.get("groq_requests", 0),
        "supadata_requests": usage.get("supadata_requests", 0),
        "input_tokens": usage.get("groq_input_tokens", 0),
        "output_tokens": usage.get("groq_output_tokens", 0),
        "supadata_credits": usage.get("supadata_credits", 0),
        "whisper_runs": usage.get("whisper_runs", 0),
        "provisional": bool(
            usage.get("supadata_precharge")
            or usage.get("unreported_usage")
        ),
    }


# ---------------- YOUTUBE VIDEO TITLE ----------------

@lru_cache(maxsize=256)
def get_video_title(video_id):

    response = requests.get(
        "https://www.youtube.com/oembed",
        params={
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "format": "json"
        },
        timeout=5
    )

    response.raise_for_status()

    data = response.json()

    title = (
        data.get("title")
        if isinstance(data, dict)
        else None
    )

    if not isinstance(title, str) or not title.strip():
        raise ValueError("No video title available.")

    return title.strip()


# ---------------- BUILD RESULTS ----------------

def make_result(
    item,
    transcript,
    source,
    translation,
    summary,
    elapsed,
    cached,
    warnings=None
):

    title_started = time.perf_counter()

    if item.get("manual"):

        title = "Pasted transcript"

    else:

        try:
            title = get_video_title(item["video_id"])

        except (requests.RequestException, ValueError):
            title = "YouTube video"

    elapsed += time.perf_counter() - title_started

    return {
        "video_id": item.get("video_id"),
        "url": item.get("url"),
        "title": title,
        "language": item["language"],
        "source": source,
        "transcript": transcript,
        "translation": translation,
        "summary": summary,
        "processing_time": round(elapsed, 3),
        "cached": cached,
        "cost": usage_snapshot(cached),
        "warnings": warnings or [],
        "example": False,
    }


# ---------------- CACHE ----------------

def read_cached(item):

    cached = pipeline.get_cached_transcript(
        item["key"]
    )

    if not cached:
        return None

    transcript, source = cached

    translated = pipeline.get_cached_translation(
        item["key"],
        item["language"]
    )

    summary = pipeline.get_cached_summary(
        item["key"],
        item["language"]
    )

    if usable_speech(transcript) and translated and summary:

        return transcript, source, translated, summary

    return None


def update_job(job_id, **values):

    with lock:

        if job_id in jobs:
            jobs[job_id].update(values)


# ---------------- TRANSCRIPT RETRIEVAL ----------------

def retrieve(item, job_id):

    if item.get("manual"):

        return item["manual"], "User-provided transcript"


    # Primary method: YouTube captions

    update_job(
        job_id,
        phase="Checking available YouTube captions"
    )

    try:

        transcript = pipeline.fetch_original_captions(
            item["video_id"]
        )

        if usable_speech(transcript):

            return transcript, "YouTube captions"

    except Exception as error:

        if type(error).__name__ in {
            "VideoUnavailable",
            "InvalidVideoId"
        }:

            raise PipelineError(
                "The video is private, removed, or unavailable. "
                "Check the link and access."
            ) from error


    # Fallback 1: Supadata Native

    update_job(
        job_id,
        phase="Trying an alternative caption provider"
    )

    transcript = pipeline.get_supadata_transcript(
        item["url"],
        mode="native"
    )

    if usable_speech(transcript):

        return transcript, "Supadata Native"


    # Fallback 2: Supadata AI

    update_job(
        job_id,
        phase="Transcribing speech with Supadata AI"
    )

    transcript = pipeline.get_supadata_transcript(
        item["url"],
        mode="generate"
    )

    if usable_speech(transcript):

        return transcript, "Supadata AI"


    # Fallback 3: Local Whisper

    audio_path = next(
    (
        BASE / "audio" / f"{item['video_id']}{ext}"
        for ext in [".mp3", ".mp4", ".m4a", ".wav"]
        if (BASE / "audio" / f"{item['video_id']}{ext}").is_file()
    ),
    None
)

    if audio_path is not None:

        update_job(
            job_id,
            phase="Running local Whisper on authorized audio"
        )

        transcript = pipeline.get_whisper_transcript(
            str(audio_path)
        )

        if usable_speech(transcript):

            return transcript, "Local Whisper"


    raise PipelineError(
        "No usable speech transcript could be retrieved. "
        "The video may be inaccessible, speechless, "
        "or the transcription providers may be unavailable. "
        "You can paste an authorized transcript instead."
    )


# ---------------- EXISTING SUBTITLES ----------------

def get_existing_translation(video_id, language):

    if not video_id:
        return None

    try:

        tracks = YouTubeTranscriptApi().list(video_id)

        candidates = sorted(
            (
                track for track in tracks

                if track.language_code.split("-")[0].lower()
                == language
            ),
            key=lambda track: track.is_generated
        )

    except Exception as error:

        print("Existing subtitle lookup failed:", error)

        return None


    for track in candidates:

        try:

            translation = track.fetch().to_raw_data()

            if usable_speech(translation):

                caption_type = (
                    "automatic"
                    if track.is_generated
                    else "manual"
                )

                print(
                    f"Translation source: YouTube subtitles "
                    f"({track.language_code}, {caption_type})"
                )

                return translation

        except Exception as error:

            print("Subtitle retrieval failed:", error)

    return None


# ---------------- BACKGROUND PROCESSING ----------------

def process_job(job_id, item):

    started = time.perf_counter()

    pipeline.reset_usage()

    update_job(
        job_id,
        status="processing",
        phase="Checking saved results"
    )

    try:

        full_cache = read_cached(item)

        if full_cache:

            result = make_result(
                item,
                *full_cache,
                time.perf_counter() - started,
                True
            )

            update_job(
                job_id,
                status="completed",
                phase="Complete",
                result=result
            )

            return


        # Retrieve original transcript

        cached = pipeline.get_cached_transcript(
            item["key"]
        )

        if cached and usable_speech(cached[0]):

            transcript, source = cached

        else:

            transcript, source = retrieve(
                item,
                job_id
            )

            pipeline.save_transcript(
                item["key"],
                transcript,
                source
            )


        warnings = []

        translation = pipeline.get_cached_translation(
            item["key"],
            item["language"]
        )

        summary = pipeline.get_cached_summary(
            item["key"],
            item["language"]
        )


        # ---------------- TRANSLATION ----------------

        if not translation:

            update_job(
                job_id,
                phase="Checking existing subtitles"
            )

            try:

                # First option: Existing YouTube subtitles

                translation = get_existing_translation(
                    item["video_id"],
                    item["language"]
                )


                # Fallback: Groq AI translation

                if not translation:

                    print(
                        "No existing subtitles available. "
                        "Switching to Groq translation."
                    )

                    update_job(
                        job_id,
                        phase="Translating transcript with AI"
                    )

                    translation = pipeline.translate_transcript(
                        transcript,
                        item["language"]
                    )


                # Save translation from either method

                pipeline.save_translation(
                    item["key"],
                    item["language"],
                    translation
                )

            except Exception:

                translation = None

                warnings.append(
                    "Translation could not be completed. "
                    "Check your Groq key, quota, and connection."
                )


        # ---------------- SUMMARY ----------------

        if not summary:

            update_job(
                job_id,
                phase="Generating timestamped key points"
            )

            try:

                summary = pipeline.summarize_transcript(
                    transcript,
                    item["language"]
                )

                pipeline.save_summary(
                    item["key"],
                    item["language"],
                    summary
                )

            except Exception as error:

                print("Summarization failed:", type(error).__name__, str(error))

                summary = None

                warnings.append(
                    "The summary could not be completed. "
                    "The original transcript remains available."
                )


        # ---------------- FINAL RESULT ----------------

        result = make_result(
            item,
            transcript,
            source,
            translation,
            summary,
            time.perf_counter() - started,
            False,
            warnings
        )

        update_job(
            job_id,
            status="completed",
            phase="Complete",
            result=result
        )


    except PipelineError as error:

        update_job(
            job_id,
            status="failed",
            phase="Unable to process",
            error=str(error),
            processing_time=round(
                time.perf_counter() - started, 3
            ),
            cost=usage_snapshot()
        )


    except Exception as error:

        app.logger.warning(
            "Processing error: %s",
            error
        )

        update_job(
            job_id,
            status="failed",
            phase="Unable to process",
            error=(
                "Processing failed. Check your API keys, "
                "connection, and local server logs."
            ),
            processing_time=round(
                time.perf_counter() - started, 3
            ),
            cost=usage_snapshot()
        )


# ---------------- WEBSITE ROUTE ----------------

@app.get("/")
def index():

    return render_template("index.html")


# ---------------- SUBMIT REQUEST ----------------

@app.post("/api/jobs")
def submit():

    started = time.perf_counter()

    body = request.get_json(silent=True) or {}

    if not isinstance(body, dict):

        return jsonify(error="Invalid request."), 400


    language = body.get("language", "en")

    url = body.get("url", "")

    manual_text = body.get("transcript", "")


    if language not in ("en", "ar"):

        return jsonify(
            error="Choose English or Arabic."
        ), 400


    if not isinstance(url, str) or not isinstance(manual_text, str):

        return jsonify(
            error="Invalid input."
        ), 400


    try:

        manual = (
            parse_manual(manual_text.strip())
            if manual_text.strip()
            else None
        )

        video_id = None

        canonical_url = None


        if manual is None:

            try:

                parsed = urlparse(url.strip())

                video_id = (
                    pipeline.extract_video_id(url.strip())
                    if parsed.scheme in {"http", "https"}
                    else None
                )

            except ValueError:

                video_id = None


            if not video_id:

                raise PipelineError(
                    "Enter a valid YouTube video URL "
                    "or paste a timestamped transcript."
                )


            canonical_url = (
                "https://www.youtube.com/watch?v="
                + video_id
            )


        key = (
            "manual-" + hashlib.sha256(
                manual_text.strip().encode()
            ).hexdigest()

            if manual

            else video_id
        )


        item = {
            "language": language,
            "video_id": video_id,
            "url": canonical_url,
            "manual": manual,
            "key": key
        }


        # HTTP 200: Saved results available

        cached = read_cached(item)

        if cached:

            return jsonify(
                status="completed",

                result=make_result(
                    item,
                    *cached,
                    time.perf_counter() - started,
                    True
                )

            ), 200


        # HTTP 202: New background job

        job_id = uuid.uuid4().hex


        with lock:

            now = time.time()

            for old_id in list(jobs):

                if (
                    jobs[old_id]["status"]
                    in {"completed", "failed"}

                    and now - jobs[old_id]["created"] > 3600
                ):

                    del jobs[old_id]


            if sum(
                job["status"] in {"queued", "processing"}
                for job in jobs.values()
            ) >= 10:

                return jsonify(
                    error=(
                        "The processing queue is full. "
                        "Please try again later."
                    )
                ), 429


            jobs[job_id] = {
                "status": "queued",
                "phase": "Waiting to start",
                "created": now
            }


        worker.submit(
            process_job,
            job_id,
            item
        )


        return jsonify(
            status="queued",
            job_id=job_id,
            phase="Waiting to start"
        ), 202


    except PipelineError as error:

        return jsonify(
            error=str(error)
        ), 400


# ---------------- JOB STATUS ----------------

@app.get("/api/jobs/<job_id>")
def status(job_id):

    with lock:

        job = jobs.get(job_id)

        if not job:

            return jsonify(
                error="This job has expired or does not exist."
            ), 404


        return jsonify({
            key: value
            for key, value in job.items()
            if key != "created"
        })


# ---------------- START APPLICATION ----------------

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        threaded=True
    )