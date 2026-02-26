import streamlit as st
import asyncio
import edge_tts
import pdfplumber
import logging
import tempfile
import os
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
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    text_parts = []
    with pdfplumber.open(tmp_path) as pdf:
        total = len(pdf.pages)
        bar   = st.progress(0, text="Extracting text from PDF...")
        for i, page in enumerate(pdf.pages, 1):
            text_parts.append(page.extract_text() or "")
            text_parts.append("\n\n")
            bar.progress(int(i / total * 40), text=f"Extracting page {i}/{total}...")
    os.unlink(tmp_path)
    return "".join(text_parts), bar

async def text_to_mp3(text, voice, progress_bar, offset=0):
    chunks    = [text[i:i+CHUNK_SIZE] for i in range(0, len(text), CHUNK_SIZE)]
    total     = len(chunks)
    remaining = 100 - offset
    buffer    = BytesIO()

    for i, chunk in enumerate(chunks, 1):
        progress_bar.progress(
            offset + int(i / total * remaining),
            text=f"Generating audio chunk {i}/{total}..."
        )
        comm = edge_tts.Communicate(chunk, voice)
        async for data in comm.stream():
            if data["type"] == "audio":
                buffer.write(data["data"])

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
    preview_text = get_preview_text(voice)
    buffer = BytesIO()
    comm = edge_tts.Communicate(preview_text, voice)
    async for data in comm.stream():
        if data["type"] == "audio":
            buffer.write(data["data"])
    return buffer.getvalue()

# ── Voice selector ────────────────────────────────────────────────────────────
voice_label = st.selectbox("🎙️ Voice", list(VOICES.keys()))
voice       = VOICES[voice_label]

col1, col2 = st.columns([1, 3])
with col1:
    if st.button("🔊 Preview Voice"):
        with st.spinner("Generating preview..."):
            preview_bytes = asyncio.run(generate_preview(voice))
        st.audio(preview_bytes, format="audio/mp3")

st.markdown("")

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab_pdf, tab_txt = st.tabs(["  📄 PDF → MP3  ", "  📝 TXT → MP3  "])

# ── PDF Tab ───────────────────────────────────────────────────────────────────
with tab_pdf:
    st.markdown("")
    uploaded_pdf = st.file_uploader("Upload a PDF file", type=["pdf"])

    if uploaded_pdf:
        st.success(f"✅ Loaded: **{uploaded_pdf.name}**")
        out_name = Path(uploaded_pdf.name).stem + ".mp3"

        if st.button("▶  Convert PDF to Audiobook", key="btn_pdf"):
            with st.spinner(""):
                text, bar = pdf_to_text(uploaded_pdf.read())

                if not text.strip():
                    st.error("❌ Could not extract text — this PDF may be image-based.")
                else:
                    mp3_bytes = asyncio.run(text_to_mp3(text, voice, bar, offset=40))
                    bar.progress(100, text="✅ Done!")
                    st.success("🎧 Your audiobook is ready!")
                    st.download_button(
                        label=f"⬇️  Download {out_name}",
                        data=mp3_bytes,
                        file_name=out_name,
                        mime="audio/mpeg"
                    )

# ── TXT Tab ───────────────────────────────────────────────────────────────────
with tab_txt:
    st.markdown("")
    uploaded_txt = st.file_uploader("Upload a TXT file", type=["txt"])

    if uploaded_txt:
        st.success(f"✅ Loaded: **{uploaded_txt.name}**")
        out_name = Path(uploaded_txt.name).stem + ".mp3"
        text     = uploaded_txt.read().decode("utf-8")
        st.info(f"📄 {len(text):,} characters — approx. {len(text)//CHUNK_SIZE + 1} chunks")

        if st.button("▶  Convert TXT to Audiobook", key="btn_txt"):
            with st.spinner(""):
                bar       = st.progress(0, text="Starting...")
                mp3_bytes = asyncio.run(text_to_mp3(text, voice, bar))
                bar.progress(100, text="✅ Done!")
                st.success("🎧 Your audiobook is ready!")
                st.download_button(
                    label=f"⬇️  Download {out_name}",
                    data=mp3_bytes,
                    file_name=out_name,
                    mime="audio/mpeg"
                )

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
