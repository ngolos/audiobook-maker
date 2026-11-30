# Self-hosted audiobook implementation

**Goal:** Public plain-HTML/Python audiobook conversion with durable jobs at thepointis.studio.
**Spec:** `../specs/2026-11-30-self-hosted-design.md`.

- [ ] Verify Edge TTS from the VPS; install isolated prerequisites.
- [ ] Test and implement pure extraction/chapter helpers, SQLite job ownership/queue, persistent audio cache and worker recovery.
- [ ] Test and implement upload/review/start/cancel/delete/download endpoints with CSRF, upload bounds and visitor isolation.
- [ ] Build the branded HTML interface with progress polling, chapter downloads, ZIP and same-browser job recovery.
- [ ] Run tests, a real VPS speech sample and full HTTP conversion; obtain independent code review.
- [ ] Back up routing, deploy non-root systemd services and Nginx location, update the Apps link, verify the live workflow and document limits.

Review focus: restart during synthesis; failed partial streams; malformed/empty PDFs; forged job/download identifiers; oversized uploads and queue saturation; same-browser recovery after page closure. No secrets or book data in git.
