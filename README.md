# Signal — AI-Powered YouTube Video Insights

## Project Overview

Signal is a bilingual AI-powered web application that transforms YouTube videos into timestamped transcripts, translations, summaries, and key takeaways.

The application is designed to minimize API usage, processing time, and memory consumption through fallback mechanisms, caching, and efficient resource management.

## Features

- YouTube video URL processing
- English and Arabic language support
- Multiple transcription providers
- Existing subtitle reuse
- AI-powered translation and summarization
- Timestamped key takeaways
- Automatic video title retrieval
- SQLite caching
- Background job processing
- API rate-limit handling
- Processing time measurement
- Estimated API costs in USD and AED
- JSON export
- Manual timestamped transcript input
- Automated fallback tests

## System Architecture

```mermaid
flowchart TD
    A[User submits YouTube URL] --> B[Flask backend]
    B --> C{Complete cached result?}

    C -->|Yes| D[Return saved results - HTTP 200]
    C -->|No| E[Background job - HTTP 202]

    E --> F{Cached transcript?}
    F -->|Yes| K[Original transcript]
    F -->|No| G[YouTube captions]

    G -->|Failure| H[Supadata Native]
    H -->|Failure| I[Supadata AI]
    I -->|Failure| J[Local Whisper]

    G -->|Success| K
    H -->|Success| K
    I -->|Success| K
    J -->|Success| K

    K --> L{Translation available in cache?}
    L -->|Yes| O[Translated transcript]
    L -->|No| M{Existing YouTube subtitles?}

    M -->|Yes| O
    M -->|No| N[Groq AI translation]
    N --> O

    O --> P[Retrieve or generate summary]
    P --> Q[Save results to SQLite]
    Q --> R[Display insights on website]
    D --> R
```

## Transcription Strategy

The system uses the following fallback order:

1. YouTube captions
2. Supadata Native transcription
3. Supadata AI speech recognition
4. Local Faster-Whisper

Whisper is loaded only when the previous methods fail and an authorized local audio or video file is available.

Supported local formats include MP3, MP4, M4A, and WAV.

## Translation and Summarization

The application checks whether subtitles already exist in the requested output language before calling the Groq API.

If existing subtitles are unavailable, Groq translates the transcript in smaller chunks.

Long transcripts are summarized using a hierarchical summarization approach. Key points are associated with original transcript timestamps.

The AI model used is `openai/gpt-oss-20b`, accessed through Groq.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python 3.13, Flask |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| Caption retrieval | youtube-transcript-api |
| Alternative transcription | Supadata API |
| Local speech recognition | Faster-Whisper |
| Translation and summarization | Groq API |
| Background processing | ThreadPoolExecutor |
| Automated testing | Python unittest |

## Installation

### 1. Create a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file in the project directory:

```env
SUPADATA_API_KEY=your_supadata_api_key
GROQ_API_KEY=your_groq_api_key
```

### 4. Start the application

```powershell
python app.py
```

Open:

http://127.0.0.1:5000

## Caching Strategy

SQLite stores transcripts, translations, and summaries.

Repeated requests for the same cached results avoid unnecessary paid API calls and significantly reduce processing time.

Translations and summaries are cached separately by video ID and output language.

## Concurrency and API Design

The Flask backend accepts requests asynchronously using HTTP 202.

Each request receives a unique job ID that allows the frontend to poll for processing updates.

Complete cached results are returned using HTTP 200.

A single background worker processes queued jobs to reduce resource contention and avoid excessive simultaneous API requests.

## Testing

Run the automated tests:

```powershell
python -m unittest test_fallbacks -v
```

Three automated fallback tests passed.

Additional manual testing covered:

- English and Arabic processing
- Long video processing
- Repeated cached requests
- Existing subtitle retrieval
- Simultaneous browser requests
- Invalid URLs and empty inputs
- Live Supadata transcription
- Live local Whisper transcription

## Performance Evaluation

The following observations were recorded during development:

| Test | Observed result |
|---|---|
| Repeated short-video requests | Less than one second |
| Cached 19-minute video | Approximately 0.03 seconds |
| Additional cost for fully cached results | AED 0.00 |
| Initial 19-minute video processing | Approximately 311 seconds |
| Estimated cost for that initial request | Approximately AED 0.032 |
| Automated fallback tests | 3 out of 3 passed |

Initial processing time varies depending on video duration, subtitle availability, API rate limits, and translation requirements.

The reported API costs are estimates based on paid-equivalent usage, not necessarily actual charges.

## Limitations

- External API rate limits can increase processing time.
- YouTube captions may be unavailable or inaccessible.
- Original spoken language cannot always be confidently identified from available subtitle tracks.
- Existing translated subtitle tracks may use different segment boundaries.
- Speech recognition, translation, and AI summaries may contain inaccuracies.
- Local Whisper requires an authorized local media file.
- The initial Whisper model download requires an internet connection.
- The single background worker limits processing throughput.
- The application is a local proof of concept, not a production-scale deployment.

## Future Improvements

- Persistent background job queue
- More detailed processing progress indicators
- Improved rate-limit-aware scheduling
- Expanded language support
- Production deployment and monitoring
- More comprehensive automated integration tests