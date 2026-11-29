import streamlit as st
import asyncio
import edge_tts
import pdfplumber
import logging
import re
import hashlib
import aiohttp
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from pdfminer.pdftypes import resolve1
from pdfminer.psparser import PSLiteral, literal_name

logging.getLogger("pdfminer").setLevel(logging.ERROR)

# ── Voices ────────────────────────────────────────────────────────────────────
VOICES = {
    # English
    "Emma (US Female)"     : "en-US-EmmaNeural",
    "Jenny (US Female)"    : "en-US-JennyNeural",
    "Aria (US Female)"     : "en-US-AriaNeural",
    "Guy (US Male)"        : "en-US-GuyNeural",
    "Davis (US Male)"      : "en-US-DavisNeural",
    "Sonia (UK Female)"    : "en-GB-SoniaNeural",
    "Ryan (UK Male)"       : "en-GB-RyanNeural",
    "Natasha (AU Female)"  : "en-AU-NatashaNeural",
    # German
    "Katja (DE Female)"    : "de-DE-KatjaNeural",
    "Conrad (DE Male)"     : "de-DE-ConradNeural",
    "Amala (DE Female)"    : "de-DE-AmalaNeural",
    # Russian
    "Svetlana (RU Female)" : "ru-RU-SvetlanaNeural",
    "Dmitry (RU Male)"     : "ru-RU-DmitryNeural",
    "Dariya (RU Female)"   : "ru-RU-DariyaNeural",
}

CHUNK_SIZE = 2000

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Audiobook Maker",
    page_icon="📖",
    layout="centered"
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Lora:wght@400;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Lora', Georgia, serif;
    }
    .stApp {
        background-color: #fdf8f2;
        color: #2d2d2d;
    }
    h1, h2, h3 { color: #2d2d2d !important; }

    .stTabs [data-baseweb="tab-list"] {
        background-color: #f0e9df;
        border-radius: 8px;
        padding: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        color: #8a7060;
        font-family: 'Lora', serif;
        font-weight: 600;
    }
    .stTabs [aria-selected="true"] {
        background-color: #c0622f !important;
        color: white !important;
        border-radius: 6px;
    }
    .stButton > button {
        background-color: #c0622f;
        color: white;
        font-family: 'Lora', serif;
        font-weight: 700;
        font-size: 16px;
        border: none;
        border-radius: 8px;
        padding: 12px 32px;
        width: 100%;
        cursor: pointer;
    }
    .stButton > button:hover {
        background-color: #a0522d;
        color: white;
    }
    .stSelectbox > div {
        background-color: #f0e9df;
        border-radius: 8px;
    }
    .stProgress > div > div {
        background-color: #c0622f;
    }
    .stDownloadButton > button {
        background-color: #4a7c59;
        color: white;
        font-family: 'Lora', serif;
        font-weight: 700;
        font-size: 16px;
        border: none;
        border-radius: 8px;
        padding: 12px 32px;
        width: 100%;
    }
    .stDownloadButton > button:hover {
        background-color: #3a6347;
        color: white;
    }
    div[data-testid="stFileUploader"] {
        background-color: #f0e9df;
        border: 2px dashed #c0622f;
        border-radius: 10px;
        padding: 8px;
    }
    .contact-box {
        background-color: #f0e9df;
        border-left: 4px solid #c0622f;
        border-radius: 8px;
        padding: 16px 20px;
        margin-top: 8px;
    }
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("<h1 style='text-align:center'>📖 Audiobook Maker</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align:center; color:#8a7060'>PDF or TXT → MP3</p>", unsafe_allow_html=True)
st.markdown("---")

# ── Helpers ───────────────────────────────────────────────────────────────────
def _pdf_pages(file_bytes):
    text_parts = []
    with pdfplumber.open(BytesIO(file_bytes)) as pdf:
        total = len(pdf.pages)
        bar   = st.progress(0, text="Extracting text from PDF...")
        for i, page in enumerate(pdf.pages, 1):
            text_parts.append((page.extract_text() or "") + "\n\n")
            bar.progress(int(i / total * 40), text=f"Extracting page {i}/{total}...")
        bookmarks = []
        try:
            page_numbers = {page.page_obj.pageid: index for index, page in enumerate(pdf.pages)}
            for level, title, dest, action, _ in pdf.doc.get_outlines():
                if dest is None and action is not None:
                    action = resolve1(action)
                    if literal_name(action.get("S")) != "GoTo":
                        continue
                    dest = action.get("D")
                if isinstance(dest, PSLiteral):
                    dest = literal_name(dest)
                if isinstance(dest, (str, bytes)):
                    dest = pdf.doc.get_dest(dest)
                dest = resolve1(dest)
                if isinstance(dest, dict):
                    dest = resolve1(dest.get("D"))
                if not isinstance(dest, (list, tuple)) or not dest:
                    continue
                page = page_numbers.get(getattr(dest[0], "objid", None))
                if page is not None:
                    bookmarks.append((level, str(title), page))
        except Exception:
            # Missing or malformed optional bookmarks must not prevent text conversion.
            bookmarks = []
    return text_parts, bookmarks, bar

def pdf_to_text(file_bytes):
    pages, _, bar = _pdf_pages(file_bytes)
    return "".join(pages), bar

def pdf_to_chapters(file_bytes):
    pages, bookmarks, bar = _pdf_pages(file_bytes)
    if bookmarks:
        level = min(item[0] for item in bookmarks)
        entries = sorted((page, title) for depth, title, page in bookmarks if depth == level)
        unique = {}
        for page, title in entries:
            unique.setdefault(page, title)
        entries = list(unique.items())
        if len(entries) > 1:
            if entries[0][0] > 0:
                opening = "".join(pages[:entries[0][0]])
                if opening.strip():
                    entries.insert(0, (0, "Opening pages"))
                else:
                    entries[0] = (0, entries[0][1])
            sections = [(title, "".join(pages[start:entries[i+1][0] if i+1 < len(entries) else len(pages)]))
                        for i, (start, title) in enumerate(entries)]
            readable = [(title, content) for title, content in sections if content.strip()]
            if readable:
                return readable, bar
    return split_chapters("".join(pages)), bar

def split_text(text):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("The file contains no readable text.")
    chunks = []
    while text:
        if len(text) <= CHUNK_SIZE:
            chunks.append(text)
            break
        window = text[:CHUNK_SIZE + 1]
        boundaries = list(re.finditer(r"[.!?…][\"»)]*\s+", window))
        end = boundaries[-1].end() if boundaries else window.rfind(" ")
        if end <= 0:
            end = CHUNK_SIZE
        chunks.append(text[:end].strip())
        text = text[end:].strip()
    return chunks

def split_chapters(text):
    """Split explicit chapter headings, retaining all source text in order."""
    lines = text.splitlines(keepends=True)
    chapter = re.compile(r"^(?:chapter|глава|kapitel)\s+(?:\d+|[ivxlcdm]+)(?:\s*[:.\-—–]\s*\S.*)?$", re.I)
    closing = re.compile(r"^(?:conclusion|заключение|afterword|послесловие|эпилог|acknowledg(?:e)?ments|благодарности|notes(?: and references)?|references|примечания(?: и ссылки)?|appendix|приложение|about the author|об авторе)(?:\s*[:—–-]\s*.*)?$", re.I)
    part = re.compile(r"^(?:part|teil|часть)\s+(?:[ivxlcdm]+|\d+|one|two|three|four|первая|вторая|третья|четв[её]ртая)\b", re.I)
    starts = []
    found_chapter = False
    for i, line in enumerate(lines):
        title = line.strip()
        if len(title) > 120 or re.search(r"[.·…]{2,}\s*\d+\s*$", title):
            continue
        if chapter.fullmatch(title):
            found_chapter = True
            start = i
            for j in range(max(0, i-3), i):
                if part.match(lines[j].strip()) and (not starts or j > starts[-1][0]):
                    start = j
                    break
            starts.append((start, title))
        elif found_chapter and closing.fullmatch(title):
            starts.append((i, title))
    if not found_chapter:
        return [("Audiobook", text)]
    if starts[0][0] > 0:
        opening = "Opening pages"
        for line in lines[:starts[0][0]]:
            if re.fullmatch(r"foreword|preface|introduction|предисловие|введение|vorwort|einleitung", line.strip(), re.I):
                opening = line.strip()
                break
        if "".join(lines[:starts[0][0]]).strip():
            starts.insert(0, (0, opening))
        else:
            starts[0] = (0, starts[0][1])
    return [(title, "".join(lines[start:starts[i+1][0] if i+1 < len(starts) else len(lines)]))
            for i, (start, title) in enumerate(starts)]

def chapter_filename(index, title):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title)
    title = re.sub(r"\s+", " ", title).strip(" .")[:100] or "Chapter"
    return f"{index:02d}_{title}.mp3"

def chapters_zip(outputs):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for index, (title, audio) in enumerate(outputs, 1):
            archive.writestr(chapter_filename(index, title), audio)
    return buffer.getvalue()

async def speech_segment(text, voice):
    for attempt in range(5):
        buffer = BytesIO()
        try:
            comm = edge_tts.Communicate(text, voice, connect_timeout=10, receive_timeout=30)
            async def collect():
                async for data in comm.stream():
                    if data["type"] == "audio":
                        buffer.write(data["data"])
            await asyncio.wait_for(collect(), timeout=420)
            if not buffer.tell():
                raise ConnectionError("The speech service returned no audio.")
            return buffer.getvalue()
        except (aiohttp.ClientError, edge_tts.exceptions.EdgeTTSException, asyncio.TimeoutError, TimeoutError, ConnectionError):
            if attempt == 4:
                raise
            await asyncio.sleep(2 * (attempt + 1))

async def text_to_mp3(text, voice, progress_bar, offset=0, chunk_cache=None, end=100):
    chunks    = split_text(text)
    total     = len(chunks)
    remaining = end - offset
    buffer    = BytesIO()
    cache = chunk_cache if chunk_cache is not None else {}

    for i, chunk in enumerate(chunks, 1):
        progress_bar.progress(offset + int((i-1) / total * remaining),
                              text=f"Generating audio chunk {i}/{total}...")
        key = hashlib.sha256((voice + "\0" + chunk).encode("utf-8")).hexdigest()
        if key not in cache:
            cache[key] = await speech_segment(chunk, voice)
        buffer.write(cache[key])
        progress_bar.progress(offset + int(i / total * remaining),
                              text=f"Completed audio chunk {i}/{total}")

    return buffer.getvalue()

PREVIEW_TEXTS = {
    "en": "Hello! This is a preview of the selected voice. I will be reading your audiobook in this tone and style.",
    "de": "Hallo! Dies ist eine Vorschau der ausgewählten Stimme. Ich werde Ihr Hörbuch in diesem Ton vorlesen.",
    "ru": "Привет! Это предварительный просмотр выбранного голоса. Я буду читать вашу аудиокнигу именно так.",
}

def get_preview_text(voice_code):
    lang = voice_code[:2].lower()
    return PREVIEW_TEXTS.get(lang, PREVIEW_TEXTS["en"])

async def generate_preview(voice):
    return await speech_segment(get_preview_text(voice), voice)

# ── Voice selector ────────────────────────────────────────────────────────────
voice_label = st.selectbox("🎙️ Voice", list(VOICES.keys()))
voice       = VOICES[voice_label]
output_mode = st.radio("Output", ["Chapter MP3s", "Single MP3"], horizontal=True)

col1, col2 = st.columns([1, 3])
with col1:
    if st.button("🔊 Preview Voice"):
        try:
            with st.spinner("Generating preview..."):
                preview_bytes = asyncio.run(generate_preview(voice))
            st.audio(preview_bytes, format="audio/mp3")
        except Exception as exc:
            st.error(f"Voice preview is temporarily unavailable: {exc}")

st.markdown("")

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab_pdf, tab_txt = st.tabs(["  📄 PDF → MP3  ", "  📝 TXT → MP3  "])

def convert_and_download(uploaded, kind):
    data = uploaded.getvalue()
    job = hashlib.sha256(data + voice.encode("utf-8") + kind.encode() + output_mode.encode()).hexdigest()
    state_key = f"audiobook_{kind}"
    # Keep only the current upload/voice result, rather than accumulating books in memory.
    if st.session_state.get(state_key, {}).get("job") != job:
        st.session_state[state_key] = {"job": job, "parts": {}}
    state = st.session_state[state_key]
    out_name = Path(uploaded.name).stem + ".mp3"
    if kind == "txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            st.error("This TXT file is not UTF-8. Save it as UTF-8 and upload it again.")
            return
        if not text.strip():
            st.error("The file contains no readable text.")
            return
        st.info(f"📄 {len(text):,} characters — {len(split_text(text))} chunks")
    if kind == "txt" and output_mode == "Chapter MP3s":
        state["sections"] = split_chapters(text)
    if state.get("sections") and output_mode == "Chapter MP3s":
        with st.expander(f"Detected sections ({len(state['sections'])})"):
            for index, (title, _) in enumerate(state["sections"], 1):
                st.write(f"{index}. {title}")
        if len(state["sections"]) == 1:
            st.caption("No chapter headings found. The text will be saved as one section.")
    complete = "audio" in state or "outputs" in state
    label = "Resume conversion" if state["parts"] and not complete else f"▶  Convert {kind.upper()} to Audiobook"
    if st.button(label, key=f"btn_{kind}"):
        try:
            bar = st.progress(0, text="Starting...")
            if kind == "pdf":
                if output_mode == "Chapter MP3s":
                    sections, bar = pdf_to_chapters(data)
                else:
                    text, bar = pdf_to_text(data)
            with st.spinner("Generating narration..."):
                if output_mode == "Chapter MP3s":
                    if kind != "pdf":
                        sections = split_chapters(text)
                    state["sections"] = sections
                    outputs = []
                    start_progress = 40 if kind == "pdf" else 0
                    for index, (title, section) in enumerate(sections, 1):
                        st.write(f"Chapter {index}/{len(sections)}: {title}")
                        audio = asyncio.run(text_to_mp3(section, voice, bar,
                            offset=start_progress + int((index-1) / len(sections) * (100-start_progress)),
                            end=start_progress + int(index / len(sections) * (100-start_progress)),
                            chunk_cache=state["parts"]))
                        outputs.append((title, audio))
                    state["zip"] = chapters_zip(outputs)
                    state["outputs"] = outputs
                else:
                    state["audio"] = asyncio.run(text_to_mp3(text, voice, bar,
                        offset=40 if kind == "pdf" else 0, chunk_cache=state["parts"]))
            state["parts"].clear()
            bar.progress(100, text="✅ Done!")
        except Exception as exc:
            st.error(f"Conversion stopped: {exc}")
            st.info("Completed audio segments are saved for this session. Click Resume conversion to retry.")
    if "audio" in state:
        st.success("🎧 Your audiobook is ready!")
        st.download_button(label=f"⬇️  Download {out_name}", data=state["audio"],
                           file_name=out_name, mime="audio/mpeg", key=f"download_{kind}")
    if "outputs" in state:
        st.success(f"🎧 {len(state['outputs'])} audio files are ready!")
        st.download_button("⬇️ Download all chapters as ZIP", data=state["zip"],
                           file_name=Path(uploaded.name).stem + "_chapters.zip",
                           mime="application/zip", key=f"download_zip_{kind}")
        with st.expander("Download individual chapters"):
            for index, (title, audio) in enumerate(state["outputs"], 1):
                st.download_button(f"⬇️ {index:02d}. {title}", data=audio,
                    file_name=chapter_filename(index, title), mime="audio/mpeg",
                    key=f"download_{kind}_{index}")

# ── PDF Tab ───────────────────────────────────────────────────────────────────
with tab_pdf:
    st.markdown("")
    uploaded_pdf = st.file_uploader("Upload a PDF file", type=["pdf"])

    if uploaded_pdf:
        st.success(f"✅ Loaded: **{uploaded_pdf.name}**")
        convert_and_download(uploaded_pdf, "pdf")

# ── TXT Tab ───────────────────────────────────────────────────────────────────
with tab_txt:
    st.markdown("")
    uploaded_txt = st.file_uploader("Upload a TXT file", type=["txt"])

    if uploaded_txt:
        st.success(f"✅ Loaded: **{uploaded_txt.name}**")
        convert_and_download(uploaded_txt, "txt")

# ── Contact ───────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown("""
<div class="contact-box">
    <p style="margin:0 0 6px 0; font-weight:700; font-size:15px; color:#2d2d2d">💬 Got an idea or suggestion?</p>
    <p style="margin:0; color:#5a4a3a; font-size:14px">
        I'd love to hear from you — whether it's a feature request, a bug, or just a hello.<br>
        📧 <a href="mailto:ngoloskokova@gmail.com" style="color:#c0622f; font-weight:600">ngoloskokova@gmail.com</a>
    </p>
</div>
""", unsafe_allow_html=True)

st.markdown("<p style='text-align:center; color:#8a7060; font-size:12px; margin-top:16px'>Powered by edge-tts · Microsoft Neural Voices</p>",
            unsafe_allow_html=True)
