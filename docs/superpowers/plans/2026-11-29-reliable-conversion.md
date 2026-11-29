# Reliable audiobook conversion

Repair the existing PDF/TXT Streamlit workflow without changing its visual design.

- [ ] Reproduce failed-segment handling, word splitting, empty input and disappearing downloads with tests.
- [ ] Isolate synthesis helpers, split at sentence/word boundaries, retry failed segments without retaining partial bytes, and retain completed segments within the current session.
- [ ] Persist finished downloads across reruns; report PDF, encoding and speech failures in the UI; keep voice previews usable.
- [ ] Run the full test suite, Streamlit smoke checks and code review. Publish the tested repair to the user's GitHub repository and verify the remote commit.

Keep uploaded text and audio out of git. Reuse only segments keyed by their text, voice and speed. Never return incomplete audio as a finished book. Keep current English, German and Russian voice options.
