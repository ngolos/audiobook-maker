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
def pdf_to_text(file_bytes):
    text_parts = []
    with pdfplumber.open(BytesIO(file_bytes)) as pdf:
        total = len(pdf.pages)
        bar   = st.progress(0, text="Extracting text from PDF...")
        for i, page in enumerate(pdf.pages, 1):
            text_parts.append(page.extract_text() or "")
            text_parts.append("\n\n")
            bar.progress(int(i / total * 40), text=f"Extracting page {i}/{total}...")
    return "".join(text_parts), bar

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

async def text_to_mp3(text, voice, progress_bar, offset=0, chunk_cache=None):
    chunks    = split_text(text)
    total     = len(chunks)
    remaining = 100 - offset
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
    job = hashlib.sha256(data + voice.encode("utf-8") + kind.encode()).hexdigest()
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
    label = "Resume conversion" if state["parts"] and "audio" not in state else f"▶  Convert {kind.upper()} to Audiobook"
    if st.button(label, key=f"btn_{kind}"):
        try:
            bar = st.progress(0, text="Starting...")
            if kind == "pdf":
                text, bar = pdf_to_text(data)
            with st.spinner("Generating narration..."):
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
