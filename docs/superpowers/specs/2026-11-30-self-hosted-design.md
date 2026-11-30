# Python audiobook service

## Intent and agreed approach
Replace the failing Streamlit dependency with a public converter on the existing VPS at `/apps/audiobook/`. The user explicitly chose a plain HTML interface and Python background processing. React and a new hosting provider are unnecessary. Keep the existing site's typography, palette and Apps directory.

## Behaviour
Upload a PDF or UTF-8 TXT, choose a voice, narration speed and chapter/single-file output. A persistent worker extracts the text, removes optional page markers, and detects PDF bookmarks or numbered chapter headings. Review the sections before starting speech generation; sections may be deselected. Download completed chapters during processing and the ZIP after completion. A single-file option produces one MP3. Closing the browser does not stop conversion; returning in the same browser restores its jobs. Retry reuses completed segments. Cancel stops future speech requests and allows a later resume.

## Architecture and alternatives
Use Flask + Gunicorn for short HTTP requests, SQLite for durable job state, and a separate systemd Python worker for long jobs. Store inputs, plans, audio segments and outputs outside the public web root. Use FFmpeg for MP3 concatenation and disk-based ZIP creation. The existing Edge TTS engine remains the voice provider; self-hosting removes Streamlit startup/session failures but cannot guarantee Microsoft's availability. A single in-request Python process would lose jobs on disconnect/restart; React would not solve background processing.

## Public access and bounds
Signed, secure, HttpOnly browser cookies isolate visitors; every job/status/download checks ownership. CSRF tokens protect mutations. No directory exposes uploaded books. Allow PDF/TXT only, up to 50 MB, 1,000 PDF pages and 1,000,000 extracted characters. Bound queued conversions and per-visitor uploads, retain inactive files for seven days, and provide delete/cancel actions. Disclose Microsoft processing before narration. No accounts, translation API or Telegram integration in this release; visitors download their own results.

## Deployment and verification
The VPS has Python 3.14, 8 GB RAM and 94 GB free; FFmpeg must be installed. Use a dedicated non-root service account, a venv, a persistent signing secret and loopback-only web listener. Add one Nginx location under the current HTTPS site; test and reload configuration with backups. Existing site routes remain unchanged. Verify visitor isolation, restart recovery, retry-without-duplicate-audio, PDF/TXT handling, ZIP validity, real Svetlana output from the VPS, API upload-to-download and published navigation. Independently review before deploying.
