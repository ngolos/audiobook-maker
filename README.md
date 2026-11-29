# Audiobook Maker

Convert a text-based PDF or UTF-8 TXT file into an MP3 using Microsoft Edge neural voices, including Russian Svetlana.

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

Use Python 3.10 or newer. For Streamlit Community Cloud, select `streamlit_app.py` as the entry point. Reboot the app after updating dependencies if it still uses an older Edge TTS installation.

Select a voice, upload the file, and convert. Speech requests that fail temporarily are retried. If conversion stops, click **Resume conversion** to keep completed segments from the current session. Keep the browser session open; reconnecting in a new session starts over. Finished downloads remain available when the page reruns.

**Chapter MP3s** creates a numbered MP3 for each section, with one ZIP download and individual chapter download buttons. PDFs use top-level bookmarks when available; otherwise PDF and TXT inputs detect numbered `Chapter`, `Глава` and `Kapitel` headings. Forewords and closing sections are kept separately. The detected sections are listed in the app. If no headings are found, the book stays in one section. **Single MP3** keeps the original one-file workflow.

Text is sent to Microsoft's speech service for narration. Scanned PDFs need OCR before uploading. TXT files must use UTF-8 encoding.

Run regression and Streamlit UI tests:

```sh
python -m unittest discover -s tests -v
```
