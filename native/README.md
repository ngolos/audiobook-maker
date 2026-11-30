# Native Audiobook Maker

Public app: https://thepointis.studio/apps/audiobook/

Flask serves the page and a visitor-owned API. Two systemd workers independently prepare uploads and narrate queued books. SQLite and files in `/var/lib/audiobook-maker` survive browser closure and service restarts. Edge TTS supplies Microsoft voices; provider outages can still require Resume narration.

## Use

Upload PDF or UTF-8 TXT, select narrator/speed/output, review detected chapters and deselect unwanted sections, then Start narration. Download individual MP3s as they finish or the final ZIP. For a translated book, translate in DeepL first and upload the exported file. Scanned PDFs require OCR.

Files expire seven days after preparation, completion, cancellation or error. Browser cookies grant access; clearing them loses access to existing jobs. No public file directory or cross-visitor job access is exposed. The app discloses Microsoft text processing before narration.

## Run

Install FFmpeg and `pip install -r native/requirements.txt`. Set `AUDIOBOOK_SECRET` to a persistent random secret and `AUDIOBOOK_DATA` to a writable directory. Use `flask --app native.web:create_app run` for local development and set `SESSION_COOKIE_SECURE=False` only in a local config when using HTTP.

Production uses Gunicorn bound to loopback port 8766 and Nginx at `/apps/audiobook/`. Run one `python -m native.worker --role prepare` and one `python -m native.worker --role convert`. Each role has an exclusive Linux lock. Uploaded PDFs are parsed in a bounded subprocess.

## Operations

`native/deploy.py` packages the service, backs up the existing vhost/catalog/code, installs isolated non-root systemd services and tests Nginx before reload. The signing secret is in `/etc/audiobook-maker.env` (root, mode 600); never commit it. Existing deployment credentials remain outside this repository.

Service names: `audiobook-web`, `audiobook-prepare`, `audiobook-convert`. Inspect `systemctl status` and `journalctl -u` for service health. Restarting a worker requeues its interrupted work and reuses atomically saved audio segments. Cancelling active work must finish before deletion is allowed.

Bounds: 50 MB/file, 1,000 PDF pages, 1 million extracted characters, 3 pending jobs/browser, 5 uploads/IP/hour, 10 global pending jobs, 3 active/queued narrations, 10 GB working storage and 2 GB free-disk reserve. Narration is serialized across books. MP3 requests retry with backoff; failed partial segments are discarded.

## Verification

`python -m unittest discover -s native/tests -v` tests visitor isolation, CSRF, queue bounds, invalid inputs, cancellation, recovery, cached resume, Unicode filenames and ZIP contents. `python native/smoke_live.py` runs two real Russian chapters through public HTTPS with Svetlana and checks both MP3s, ZIP and cross-visitor denial, then deletes its own test files.

Legacy Streamlit remains in `streamlit_app.py`; native production does not import or depend on Streamlit.
