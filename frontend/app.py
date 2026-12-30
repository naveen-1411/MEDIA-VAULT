"""MediaVault: Multimedia Steganography (Streamlit frontend).

Secure. Encrypt. Conceal. Recover.

This file is presentation and page routing only. All encryption, steganography,
capacity, quality-metric, authentication, history and storage work is done by
the existing ``backend`` and ``frontend.ui`` modules.
"""

import html
import inspect
import io
import math
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import altair as alt  # installed with Streamlit
import numpy as np  # installed with Streamlit
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image
import soundfile as sf

from backend.application_bootstrap import build_sqlalchemy_auth, configure_database, ensure_local_sqlite_schema
from backend.database.history_repository import HistoryRepository
from backend.database.file_repository import StoredFileRepository
from backend.services.media_workflow_service import MediaWorkflowService
from backend.storage.file_manager import FileManager, StorageAccessDenied
from backend.storage.r2_client import R2Client
from backend.security.configuration import ConfigurationError, validate_environment
from backend.security.file_validation import (
    FileValidationError,
    reject_tiff_upload,
    validate_upload,
    validate_upload_size,
)
from frontend.ui.auth_page import logout, render_auth
from frontend.ui.research_dashboard import render_research_page

from backend.modules.image_stego import (
    encode_image, decode_image, image_capacity_bytes, image_psnr
)
from backend.modules.audio_stego import (
    encode_audio, decode_audio, audio_capacity_bytes, audio_snr_db
)
from backend.modules.video_stego import (
    encode_video, decode_video, video_capacity_bytes
)

# -----------------------------------------------------------------------------
# Page configuration and supported formats
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="MediaVault: Multimedia Steganography",
    page_icon="🔐",
    layout="wide",
    initial_sidebar_state="auto",  # open on desktop, collapsed on small screens
)

audio_mime_types = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "ogg": "audio/ogg",
}
audio_format_names = {"wav": "WAV", "mp3": "MP3", "flac": "FLAC", "ogg": "OGG"}
available_audio_formats = sf.available_formats()
audio_input_types = [
    extension
    for extension, format_name in audio_format_names.items()
    if format_name in available_audio_formats
]
image_input_types = ["png", "bmp", "jpg", "jpeg"]
video_input_types = ["avi", "mp4", "mov"]

NAV_LABELS = {
    "Dashboard": ":material/space_dashboard: Dashboard",
    "Image": ":material/image: Image Steganography",
    "Audio": ":material/graphic_eq: Audio Steganography",
    "Video": ":material/movie: Video Steganography",
    "Capacity": ":material/data_usage: Capacity Comparison",
    "Animations": ":material/play_circle: Animations",
    "Research": ":material/science: Research",
    "About": ":material/info: About",
    "History": ":material/history: History",
    "My Stored Files": ":material/folder_open: My Stored Files",
    "Admin": ":material/admin_panel_settings: Admin",
}

# Lucide-style line icons, drawn inline so no extra package or network call is needed.
ICON_PATHS = {
    "vault": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><circle cx="12" cy="11" r="2"/><path d="M12 13v3"/>',
    "image": '<rect width="18" height="18" x="3" y="3" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
    "audio": '<path d="M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3"/>',
    "video": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18M3 7.5h4M3 12h18M3 16.5h4M17 3v18M17 7.5h4M17 16.5h4"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9L9.6 3.9A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "hide": '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 10 8 10 8a13.2 13.2 0 0 1-1.67 2.68M6.6 6.6A13.5 13.5 0 0 0 2 12s3 8 10 8a9.3 9.3 0 0 0 5.4-1.6M2 2l20 20M14.1 14.1a3 3 0 1 1-4.2-4.2"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
    "unlock": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>',
}


def icon(name: str, size: int = 22) -> str:
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON_PATHS[name]}</svg>'
    )


# -----------------------------------------------------------------------------
# Streamlit version compatibility (keeps older and newer releases working)
# -----------------------------------------------------------------------------
def stretch(element) -> dict:
    """Full-width keyword arguments for the installed Streamlit version."""
    width = inspect.signature(element).parameters.get("width")
    if width is not None and width.default in ("content", "stretch"):
        return {"width": "stretch"}
    return {"use_container_width": True}


def render_html(markup: str) -> None:
    """Render trusted markup. Callers must html.escape() any user-controlled value."""
    st.markdown(" ".join(line.strip() for line in markup.splitlines() if line.strip()), unsafe_allow_html=True)


def card(name: str):
    """A white, rounded card (styled by the theme CSS). ``name`` must be unique within one page run."""
    return st.container(key=f"card_{name}")


# -----------------------------------------------------------------------------
# Theme
# -----------------------------------------------------------------------------
render_html(
    """
    <style>
    :root {
        --navy: #10262b; --ink: #25393d; --muted: #586a6c; --line: #d6dcd7; --violet: #155e63; --blue: #155e63;
        --tint: #e8efed; --bg: #f4f5f2; --bit: #e39b17; --bit-ink: #2c1d00;
        --serif: "Source Serif", "Source Serif 4", "Source Serif Pro", Georgia, serif;
        --mono: "Source Code Pro", "Source Code", Consolas, "Liberation Mono", monospace;
    }
    html, [data-testid="stMain"] { scroll-behavior: smooth; }
    .stApp { background: var(--bg); color: var(--ink); }
    header[data-testid="stHeader"] { background: transparent; }
    .block-container, [data-testid="stMainBlockContainer"] { max-width: 1160px; padding-top: 3.4rem; padding-bottom: 4rem; }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4 { color: var(--navy); font-family: var(--serif); font-weight: 600; letter-spacing: -.01em; }
    .stApp h3 { font-size: 1.3rem; }
    [data-testid="stHeaderActionElements"] { display: none; }
    [data-testid="stMarkdownContainer"]:has(> div:last-child) { margin-bottom: 0; }
    /* Scrollbar */
    html, [data-testid="stMain"], [data-testid="stSidebarContent"] { scrollbar-width: thin; scrollbar-color: #7f9a9a var(--tint); }
    #mv-scroll-progress { position: fixed; top: 0; left: 0; height: 2px; width: 100%; transform-origin: 0 50%; transform: scaleX(0); background: var(--bit); z-index: 1000000; pointer-events: none; }
    /* Sidebar */
    [data-testid="stSidebar"] { background: #10262b; transition: transform .3s ease, width .3s ease, min-width .3s ease; }
    [data-testid="stSidebar"] :is(p, span, label, [data-testid="stCaptionContainer"]) { color: #dbe5e3; }
    [data-testid="stSidebarCollapseButton"] * { color: #dbe5e3; }
    [data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [role="radiogroup"], [data-testid="stSidebar"] [role="radiogroup"] > div,
    [data-testid="stSidebar"] :is(.element-container, .stElementContainer):has([role="radiogroup"]), [data-testid="stSidebar"] .stRadio { width: 100% !important; }
    [data-testid="stSidebar"] [role="radiogroup"] { gap: 0; }
    [data-testid="stSidebar"] [role="radiogroup"] label { width: 100%; margin: 0; padding: .5rem .75rem; border-left: 3px solid transparent; transition: background .2s ease, border-color .2s ease; }
    [data-testid="stSidebar"] [role="radiogroup"] label > div:first-child:not(:has([data-testid="stMarkdownContainer"])),
    [data-testid="stSidebar"] [role="radiogroup"] label > div > div:first-child:not([data-testid="stMarkdownContainer"]) { display: none; }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(255,255,255,.06); }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) { background: rgba(255,255,255,.09); border-left-color: var(--bit); }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) * { color: #fff; font-weight: 600; }
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:focus-visible) { outline: 2px solid var(--bit); }
    [data-testid="stSidebar"] [data-testid^="stBaseButton-"] { background: transparent; border-color: #486369; }
    .brand { padding-bottom: .9rem; border-bottom: 1px solid #31494e; margin-bottom: .4rem; }
    .brand-name { font-family: var(--serif); font-size: 1.5rem; font-weight: 600; color: #fff; line-height: 1.1; }
    .brand-name::after { content: ""; display: inline-block; width: 7px; height: 7px; margin-left: 4px; background: var(--bit); }
    .brand-sub { color: #9fb4b4; font-size: .78rem; margin-top: .2rem; }
    .secure-box { border-top: 1px solid #31494e; border-bottom: 1px solid #31494e; padding: .8rem 0; }
    .secure-title { display: flex; align-items: center; gap: .55rem; color: #fff; font-weight: 600; font-size: .84rem; }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: #55c795; flex: none; } .dot.off { background: #7d9396; }
    .secure-text { color: #9fb4b4; font-size: .76rem; line-height: 1.55; margin-top: .35rem; }
    /* Panels: flat, ruled, square-shouldered */
    [class*="st-key-card_"] { background: #fff; border: 1px solid var(--line); border-radius: 6px; padding: 1.3rem; box-sizing: border-box; transition: border-color .2s ease; }
    [class*="st-key-card_"]:focus-within { border-color: #7f9a9a; }
    [class*="st-key-card_"] :is(.element-container, .stElementContainer, .stFileUploader, .stTextArea, .stTextInput, .stButton, .stDownloadButton, .stMarkdown, .stRadio, .stImage, [data-testid="stImage"]) { width: 100% !important; max-width: 100%; }
    [class*="st-key-card_"] img { max-width: 100%; }
    /* Page and section headings */
    .page-head { border-bottom: 1px solid var(--navy); padding-bottom: .9rem; margin-bottom: 1.1rem; }
    .page-title { font-family: var(--serif); color: var(--navy); font-size: 2.1rem; font-weight: 600; line-height: 1.15; }
    .page-sub { color: var(--muted); font-size: .95rem; margin-top: .35rem; }
    .section-title { font-family: var(--serif); color: var(--navy); font-size: 1.45rem; font-weight: 600; margin-top: 2.6rem; padding-top: 1rem; border-top: 1px solid var(--navy); }
    .section-sub { color: var(--muted); font-size: .9rem; margin: .2rem 0 .4rem; }
    .tile { width: 34px; height: 34px; display: grid; place-items: center; color: var(--violet); flex: none; }
    .step { display: flex; gap: .8rem; align-items: center; margin-bottom: .3rem; }
    .step-n { width: 28px; height: 28px; display: grid; place-items: center; border: 1px solid var(--navy); border-radius: 50%; color: var(--navy); font-family: var(--serif); flex: none; }
    .step-t { color: var(--navy); font-family: var(--serif); font-weight: 600; font-size: 1.15rem; }
    .step-s { color: var(--muted); font-size: .8rem; }
    /* Controls */
    [data-testid^="stBaseButton-"] { position: relative; overflow: hidden; border-radius: 4px; min-height: 2.7rem; transition: background .18s ease, border-color .18s ease, color .18s ease, transform .1s ease; }
    [data-testid="stBaseButton-secondary"] { background: #fff; border: 1px solid #aab8b5; }
    [data-testid="stBaseButton-secondary"]:hover { border-color: var(--navy); }
    [data-testid="stBaseButton-primary"] { background: var(--violet); border: 1px solid var(--violet); color: #fff; font-weight: 600; }
    [data-testid="stBaseButton-primary"] * { color: #fff; }
    [data-testid="stBaseButton-primary"]:hover { background: var(--navy); border-color: var(--navy); color: #fff; }
    [data-testid^="stBaseButton-"]:active:not(:disabled) { transform: translateY(1px); }
    [data-testid^="stBaseButton-"]:focus-visible { outline: 2px solid var(--bit); outline-offset: 2px; }
    .mv-ripple { position: absolute; border-radius: 50%; background: currentColor; opacity: .18; pointer-events: none; transform: scale(0); animation: ripple .5s ease-out forwards; }
    [data-baseweb="input"], [data-baseweb="textarea"] { border: 1px solid #c3ceca; }
    [data-testid="stFileUploader"] section { border: 1px dashed #8da39f; border-radius: 4px; background: #fafbf9; transition: background .2s ease, border-color .2s ease; }
    [data-testid="stFileUploader"] section:hover { border-color: var(--violet); background: var(--tint); }
    [data-testid="stFileUploader"] section.mv-drag { border: 2px solid var(--bit); background: #fdf4e0; }
    .upload-info { color: var(--muted); font-size: .78rem; line-height: 1.5; }
    .file-chip { display: flex; gap: .7rem; align-items: center; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); padding: .6rem 0; color: var(--violet); animation: appear .35s ease both; }
    .file-name { color: var(--navy); font-weight: 600; font-size: .9rem; overflow-wrap: anywhere; }
    .file-meta { color: var(--muted); font-size: .76rem; }
    [data-testid="stMetric"] { border-top: 2px solid var(--navy); padding: .55rem 0 .3rem; }
    [data-testid="stMetricValue"] { color: var(--navy); font-family: var(--serif); font-size: 1.7rem; }
    [data-testid="stAlert"] { border-radius: 4px; animation: appear .3s ease both; }
    /* Processing panel */
    .working { border: 1px solid var(--line); border-radius: 4px; background: #fff; padding: .85rem 1rem; }
    .working-row { display: flex; flex-wrap: wrap; gap: 1.1rem; }
    .working-step { font-size: .8rem; padding-bottom: .2rem; border-bottom: 2px solid transparent; animation: glowstep var(--cycle) ease-in-out infinite; }
    .working-bar { height: 3px; margin: .6rem 0 .5rem; background: linear-gradient(90deg, var(--line) 35%, var(--bit) 35% 65%, var(--line) 65%); background-size: 300% 100%; animation: sweep 1.4s linear infinite; }
    .working-note { font-size: .74rem; color: var(--muted); }
    /* Dashboard */
    .hero-title { color: var(--navy); font-family: var(--serif); font-size: clamp(2.2rem, 4.2vw, 3.35rem); font-weight: 600; letter-spacing: -.022em; line-height: 1.08; margin: .4rem 0 1rem; }
    .hero-text { color: var(--ink); font-size: 1.06rem; line-height: 1.65; max-width: 30rem; margin-bottom: .5rem; }
    .st-key-carriers { gap: 0; }
    [class*="st-key-carrier_"] { border-bottom: 1px solid var(--line); padding: .9rem .4rem; transition: background .2s ease; }
    [class*="st-key-carrier_"]:hover { background: #fff; }
    .carrier-name { display: flex; align-items: center; gap: .6rem; font-family: var(--serif); font-size: 1.3rem; color: var(--navy); }
    .carrier-text { color: var(--ink); font-size: .9rem; line-height: 1.5; }
    .carrier-meta { color: var(--muted); font-size: .82rem; line-height: 1.5; }
    .flow { display: grid; grid-template-columns: repeat(5, minmax(0,1fr)); margin-top: 1rem; position: relative; }
    .flow-step { position: relative; border-top: 1px solid #8da39f; padding: 1.3rem 1.2rem .4rem 0; cursor: help; color: var(--navy); }
    .flow-step::before { content: ""; position: absolute; top: -5px; left: 0; width: 9px; height: 9px; background: var(--navy); }
    .flow-step::after { content: ""; position: absolute; top: -2px; left: 0; width: 100%; height: 3px; background: var(--bit); transform: scaleX(0); transform-origin: left; animation: relay 7.5s linear infinite; animation-delay: var(--d); }
    .flow-title { font-family: var(--serif); font-size: 1.05rem; font-weight: 600; }
    .flow-desc { color: var(--muted); font-size: .8rem; }
    .flow-more { opacity: 0; font-size: .8rem; line-height: 1.5; margin-top: .45rem; transition: opacity .25s ease; }
    .flow-step:hover .flow-more, .flow-step:focus .flow-more { opacity: 1; }
    .flow-step:focus-visible { outline: 2px solid var(--bit); }
    .facts { margin-top: .5rem; }
    .fact { display: grid; grid-template-columns: 12rem 1fr; gap: 1rem; padding: .6rem 0; border-bottom: 1px solid var(--line); }
    .fact-k { color: var(--muted); font-size: .86rem; } .fact-v { color: var(--navy); font-size: .92rem; }
    .stats { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); margin: .6rem 0; }
    .stat { border-left: 1px solid var(--line); padding: .2rem 1.1rem; } .stat:first-child { border-left: 0; padding-left: 0; }
    @property --n { syntax: "<integer>"; initial-value: 0; inherits: false; }
    .stat-n { font-family: var(--serif); font-size: 2.4rem; color: var(--navy); line-height: 1.1; }
    .stat-n::after { counter-reset: n var(--n); content: counter(n); --n: var(--to); animation: count 1s ease-out both; }
    .stat-k { color: var(--muted); font-size: .82rem; }
    /* Explainers */
    .bit-row { display: grid; grid-template-columns: 2.6rem repeat(8, minmax(0,1fr)) 2.4rem; gap: 3px; align-items: center; margin: 4px 0; font-family: var(--mono); }
    .bit-row > span { font-size: .72rem; color: var(--muted); }
    .bit { text-align: center; padding: .3rem 0; background: var(--tint); color: var(--ink); font-size: .8rem; }
    .bit.lsb { background: var(--bit); color: var(--bit-ink); font-weight: 700; }
    .bits-caption { color: var(--muted); font-size: .76rem; margin-top: .6rem; }
    .bars { margin-top: .5rem; }
    .bar-row { display: grid; grid-template-columns: 5rem 1fr 7rem; gap: .7rem; align-items: center; margin: .55rem 0; font-size: .84rem; color: var(--navy); }
    .bar-track { height: 8px; background: var(--tint); } .bar-fill { height: 100%; min-width: 3px; background: var(--violet); }
    .track { display: grid; grid-template-columns: repeat(7, minmax(0,1fr)); margin: .4rem 0 1rem; }
    .node { border-top: 2px solid var(--line); padding: .5rem .3rem 0 0; color: var(--muted); font-size: .76rem; }
    .node b { display: block; font-family: var(--serif); font-size: 1.15rem; }
    .node.on { border-top-color: var(--bit); color: var(--navy); }
    .demo { border-left: 3px solid var(--bit); padding: .3rem 0 .3rem 1rem; margin-top: .5rem; }
    .demo-tag { display: block; font-size: .76rem; color: var(--muted); margin-bottom: .5rem; }
    .demo-line { font-family: var(--mono); font-size: .84rem; color: var(--navy); margin: .35rem 0; overflow-wrap: anywhere; }
    .wave { display: flex; align-items: center; gap: 4px; height: 76px; margin-bottom: .6rem; }
    .wave i { flex: 1; background: var(--violet); animation: wave 2.4s ease-in-out infinite; }
    .frames { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: .5rem; }
    .frame { border: 3px solid var(--navy); padding: 5px; background: #fff; }
    .pixels { display: grid; grid-template-columns: repeat(5, 1fr); gap: 3px; }
    .pixels i { aspect-ratio: 1; background: var(--tint); } .pixels i.p { animation: pixel 4s ease-in-out infinite; }
    .frame-label { text-align: center; color: var(--muted); font-size: .72rem; margin-top: .3rem; }
    .cmp { width: 100%; border-collapse: collapse; font-size: .82rem; }
    .cmp th, .cmp td { border: 0; border-bottom: 1px solid var(--line); padding: .35rem .4rem; text-align: left; color: var(--navy); }
    .cmp code { font-family: var(--mono); background: none; color: var(--ink); padding: 0; }
    .cmp b { background: var(--bit); color: var(--bit-ink); padding: 0 .2rem; }
    @keyframes ripple { to { transform: scale(2.6); opacity: 0; } }
    @keyframes appear { from { opacity: 0; } }
    @keyframes glowstep { 0%, 30%, 100% { border-color: transparent; } 8%, 22% { border-color: var(--bit); } }
    @keyframes sweep { from { background-position: 100% 0; } to { background-position: 0 0; } }
    @keyframes count { from { --n: 0; } }
    @keyframes relay { 0% { transform: scaleX(0); opacity: 1; } 20% { transform: scaleX(1); opacity: 1; } 24%, 100% { transform: scaleX(1); opacity: 0; } }
    @keyframes wave { 0%, 100% { transform: scaleY(.6); } 50% { transform: scaleY(1); } }
    @keyframes pixel { 0%, 100% { background: var(--tint); } 25%, 60% { background: var(--bit); } }
    @media (max-width: 900px) {
        .flow { grid-template-columns: 1fr; }
        .flow-step { border-top: 0; border-left: 1px solid #8da39f; padding: 0 0 1.1rem 1.2rem; }
        .flow-step::before { top: 5px; left: -5px; } .flow-step::after { display: none; } .flow-more { opacity: 1; }
        .track, .stats { grid-template-columns: repeat(2, minmax(0,1fr)); gap: .6rem 0; }
    }
    @media (max-width: 640px) {
        .block-container, [data-testid="stMainBlockContainer"] { padding-left: 1rem; padding-right: 1rem; }
        .frames { grid-template-columns: repeat(2, minmax(0,1fr)); }
        .bar-row { grid-template-columns: 3.5rem 1fr 5.5rem; }
        .fact { grid-template-columns: 1fr; gap: .1rem; }
    }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
    </style>
    """
)


# -----------------------------------------------------------------------------
# Reusable helpers
# -----------------------------------------------------------------------------
def format_bytes(value: int) -> str:
    """Format a byte count for readable capacity metrics."""
    value = float(value)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:,.1f} {unit}" if unit != "bytes" else f"{int(value):,} bytes"
        value /= 1024
    return f"{value:,.1f} GB"


def render_hero(title: str, subtitle: str, icon_name: str = "vault") -> None:
    """Compact page header."""
    render_html(
        f'<div class="page-head"><div class="page-title">{html.escape(title)}</div>'
        f'<div class="page-sub">{html.escape(subtitle)}</div></div>'
    )


def section_title(title: str, subtitle: str = "") -> None:
    render_html(f'<div class="section-title">{title}</div><div class="section-sub">{subtitle}</div>')


def step_header(number: int, title: str, subtitle: str) -> None:
    render_html(
        f'<div class="step"><div class="step-n">{number}</div>'
        f'<div><div class="step-t">{title}</div><div class="step-s">{subtitle}</div></div></div>'
    )


def upload_info(extensions) -> None:
    """Supported formats plus the upload limit taken from existing configuration."""
    limit = st.get_option("server.maxUploadSize") * 1024 * 1024
    configured = os.getenv("UPLOAD_LIMIT_BYTES", "").strip()
    if configured.isdigit() and int(configured) > 0:
        limit_text = f"Maximum {format_bytes(min(limit, int(configured)))} per file"
    else:
        limit_text = f"Up to {format_bytes(limit)} per file (security checks may set a lower limit)"
    formats = ", ".join(ext.upper() for ext in extensions) if extensions else "Any file type except TIFF"
    render_html(f'<div class="upload-info">Supported: {formats}. {limit_text}.</div>')


def file_chip(name: str, size: int) -> None:
    extension = name.rsplit(".", 1)[-1].upper() if "." in name else "FILE"
    render_html(
        f'<div class="file-chip">{icon("file")}<div><div class="file-name">{html.escape(name)}</div>'
        f'<div class="file-meta">{html.escape(extension)} · {format_bytes(size)}</div></div></div>'
    )


def validate_media_upload(upload, data: bytes) -> None:
    validate_upload_size(data)
    validate_upload(upload.name, data, getattr(upload, "type", None))


def check_selected_media(upload, data: bytes) -> bool:
    """Show file details and run the existing validation as soon as a file is chosen."""
    file_chip(upload.name, len(data))
    try:
        validate_media_upload(upload, data)
    except Exception as exc:
        st.error(f"This file can't be used: {exc}")
        return False
    return True


def get_secret(key_prefix: str):
    mode = st.radio(
        "Payload type",
        ["Text", "File"],
        horizontal=True,
        key=f"{key_prefix}_payload_mode",
    )
    if mode == "Text":
        text = st.text_area(
            "Text to embed",
            height=115,
            placeholder="Enter the confidential message you want to hide...",
            key=f"{key_prefix}_secret_text",
        )
        return text.encode("utf-8"), "secret_message.txt" if text else None

    uploaded = st.file_uploader(
        "Choose the secret file (or drag and drop it here)",
        key=f"{key_prefix}_secret_file",
    )
    upload_info(None)
    if uploaded:
        try:
            validate_upload_size(uploaded.getvalue())
            reject_tiff_upload(uploaded.name, uploaded.getvalue())
        except FileValidationError as exc:
            st.error(str(exc))
            return None, None
        file_chip(uploaded.name, len(uploaded.getvalue()))
        return uploaded.getvalue(), uploaded.name
    return None, None


def download_secret(data: bytes, name: str, key: str = "download_secret"):
    st.success(f"Secret content extracted and authenticated successfully ({format_bytes(len(data))}).")
    st.download_button(
        "Download extracted content",
        data=data,
        file_name=name,
        mime="application/octet-stream",
        key=key,
        **stretch(st.download_button),
    )


def save_to_private_storage(prefix: str, filename: str, result: bytes) -> None:
    if current_user and st.button("Save to private storage", key=f"{prefix}_save_cloud", **stretch(st.button)):
        try:
            manager = FileManager(R2Client(), StoredFileRepository(db_session))
            manager.upload(current_user.id, filename, result)
            st.success("Saved to private storage.")
        except Exception:
            st.error("Cloud storage is unavailable.")


def run_media_processor(processor, *, media_type, operation_type, carrier_format,
                        carrier_size, payload_size, postprocessor=None):
    if current_user is None:
        return processor()
    workflow = MediaWorkflowService(HistoryRepository(db_session))
    return workflow.run(
        user_id=current_user.id,
        media_type=media_type,
        operation_type=operation_type,
        carrier_format=carrier_format,
        carrier_size=carrier_size,
        payload_size=payload_size,
        processor=processor,
        postprocessor=postprocessor,
    )


# -----------------------------------------------------------------------------
# Presentation-only helpers: interaction script, progress, charts and analysis.
# Nothing here encrypts, embeds or changes any file.
# -----------------------------------------------------------------------------
ENHANCER_JS = """
(function () {
  const w = window.__MV_TARGET__, d = w.document;
  if (w.__mvEnhanced) return;
  w.__mvEnhanced = true;
  const s = d.createElement("script");
  s.textContent = "(" + function () {
    const bar = document.createElement("div");
    bar.id = "mv-scroll-progress";
    bar.setAttribute("aria-hidden", "true");
    document.body.appendChild(bar);
    document.addEventListener("scroll", function (e) {
      const el = e.target === document ? document.documentElement : e.target;
      if (!el.matches || !el.matches('html, [data-testid="stMain"], [data-testid="stAppViewContainer"]')) return;
      const room = el.scrollHeight - el.clientHeight;
      bar.style.transform = "scaleX(" + (room > 0 ? el.scrollTop / room : 0) + ")";
    }, true);
    document.addEventListener("pointerdown", function (e) {
      const b = e.target.closest && e.target.closest('button[data-testid^="stBaseButton"]');
      if (!b || b.disabled) return;
      const r = b.getBoundingClientRect(), size = Math.max(r.width, r.height);
      const dot = document.createElement("span");
      dot.className = "mv-ripple";
      dot.style.cssText = "width:" + size + "px;height:" + size + "px;left:" + (e.clientX - r.left - size / 2) + "px;top:" + (e.clientY - r.top - size / 2) + "px";
      b.appendChild(dot);
      setTimeout(function () { dot.remove(); }, 650);
    }, true);
    const zone = function (e) { return e.target.closest && e.target.closest('[data-testid="stFileUploader"] section'); };
    document.addEventListener("dragover", function (e) { const z = zone(e); if (z) z.classList.add("mv-drag"); }, true);
    document.addEventListener("dragleave", function (e) { const z = zone(e); if (z && !z.contains(e.relatedTarget)) z.classList.remove("mv-drag"); }, true);
    document.addEventListener("drop", function (e) { const z = zone(e); if (z) z.classList.remove("mv-drag"); }, true);
  }.toString() + ")();";
  d.head.appendChild(s);
})();
"""


def embed_html(markup: str, height: int) -> None:
    """Show a self-contained HTML document in an iframe on old and new Streamlit."""
    if hasattr(st, "iframe"):
        st.iframe(markup, height="content")
    else:
        components.html(markup, height=height, scrolling=True)


def install_enhancements() -> None:
    """Ripple, drag-over highlight and scroll progress. Safe to call on every rerun."""
    with st.container(key="mv_enhancer"):
        if hasattr(st, "html") and "unsafe_allow_javascript" in inspect.signature(st.html).parameters:
            st.html(f"<script>{ENHANCER_JS.replace('window.__MV_TARGET__', 'window')}</script>",
                    unsafe_allow_javascript=True)
        else:
            components.html(f"<script>{ENHANCER_JS.replace('window.__MV_TARGET__', 'window.parent')}</script>", height=0)


@contextmanager
def working(steps):
    """Animated indicator shown while a blocking backend call runs (illustrative only)."""
    slot = st.empty()
    cycle = len(steps) * 0.7
    chips = "".join(
        f'<span class="working-step" style="--cycle:{cycle:.1f}s;animation-delay:{i * 0.7:.1f}s">{step}</span>'
        for i, step in enumerate(steps)
    )
    with slot:
        render_html(
            f'<div class="working" role="status"><div class="working-row">{chips}</div><div class="working-bar"></div>'
            '<div class="working-note">Processing your file. The moving steps illustrate the workflow; '
            'they are not a live progress reading.</div></div>'
        )
    try:
        yield
    finally:
        slot.empty()


def record_capacity(media: str, name: str, capacity: int) -> None:
    st.session_state.setdefault("mv_capacity", {})[media] = {"file": name, "bytes": int(capacity)}


def record_operation(kind: str, payload: int = 0) -> None:
    stats = st.session_state.setdefault("mv_session", {"embeds": 0, "extracts": 0, "payload": 0})
    stats[kind] += 1
    stats["payload"] += payload


def record_quality(media: str, metric: str, value: float, label: str) -> None:
    if math.isfinite(value):
        log = st.session_state.setdefault("mv_quality", [])
        log.append({"Carrier": media, "Metric": metric, "dB": round(float(value), 2), "File": label,
                    "Run": f"#{len(log) + 1} {label}"})


def clear_session_visuals() -> None:
    """Forget file names, previews and counts gathered for the charts (used on logout)."""
    for key in ("mv_capacity", "mv_quality", "mv_session", "img_cover_bytes", "aud_cover_bytes",
                "vid_cover_bytes", "img_analysis", "aud_analysis", "vid_analysis"):
        st.session_state.pop(key, None)


def capacity_usage(payload_size: int, capacity: int) -> None:
    if capacity > 0:
        share = payload_size / capacity
        st.progress(min(share, 1.0), text=f"Your payload: {format_bytes(payload_size)}, "
                                          f"{share:.2%} of the estimated capacity")


def stat_tiles(items) -> None:
    render_html('<div class="stats">' + "".join(
        f'<div class="stat"><div class="stat-n" style="--to:{int(value)}" role="img" aria-label="{int(value)}"></div>'
        f'<div class="stat-k">{html.escape(label)}</div></div>' for label, value in items
    ) + "</div>")


def bar_chart(rows, x: str, y: str, tooltip, height: int = 240, color: str = "#155e63") -> None:
    chart = (
        alt.Chart(alt.Data(values=rows))
        .mark_bar(color=color, size=46)
        .encode(x=alt.X(f"{x}:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, labelLimit=160)),
                y=alt.Y(f"{y}:Q", title=y), tooltip=tooltip)
        .properties(height=height)
    )
    st.altair_chart(chart, **stretch(st.altair_chart))


def capacity_chart(results) -> None:
    rows = [{"Carrier": k, "KB": round(v / 1024, 2), "Capacity": format_bytes(v)} for k, v in results.items()]
    bar_chart(rows, "Carrier", "KB", ["Carrier:N", "Capacity:N"])


def quality_charts() -> None:
    """PSNR and SNR measure different things, so each gets its own axis."""
    log = st.session_state.get("mv_quality", [])
    if not log:
        st.caption("Quality results appear here after you embed data in this session.")
        return
    groups = sorted({(row["Carrier"], row["Metric"]) for row in log})
    for col, (media, metric) in zip(st.columns(len(groups)), groups):
        with col:
            st.markdown(f"**{media} {metric} (dB)**")
            rows = [r for r in log if r["Carrier"] == media and r["Metric"] == metric][-6:]
            bar_chart(rows, "Run", "dB", ["File:N", "dB:Q"], height=200)


def lsb_binary(value: int, bits: int = 8) -> str:
    text = format(int(value) & ((1 << bits) - 1), f"0{bits}b")
    return f"<code>{text[:-1]}<b>{text[-1]}</b></code>"


def values_table(where: str, pairs, bits: int = 8) -> None:
    rows = "".join(
        f"<tr><td>{html.escape(label)}</td><td>{before}</td><td>{lsb_binary(before, bits)}</td>"
        f"<td>{after}</td><td>{lsb_binary(after, bits)}</td></tr>" for label, before, after in pairs
    )
    render_html(f'<table class="cmp"><tr><th>{where}</th><th>Before</th><th>Binary</th><th>After</th>'
                f'<th>Binary</th></tr>{rows}</table>')


def analyse_image(cover: bytes, stego: bytes):
    before = np.asarray(Image.open(io.BytesIO(cover)).convert("RGB"))
    after = np.asarray(Image.open(io.BytesIO(stego)).convert("RGB"))
    if before.shape != after.shape:
        return None
    changed = before != after
    pairs = [(f"x {x}, y {y}, {'RGB'[c]}", int(before[y, x, c]), int(after[y, x, c]))
             for y, x, c in np.argwhere(changed)[:6]]
    # Difference map: faded original with every changed pixel painted amber.
    grey = before.mean(axis=2)
    view = np.repeat((170 + grey / 3).astype(np.uint8)[:, :, None], 3, axis=2)
    view[changed.any(axis=2)] = (217, 119, 6)
    preview = Image.fromarray(view)
    preview.thumbnail((900, 900), Image.Resampling.BOX)
    return {"changed": int(changed.sum()), "total": int(changed.size), "pairs": pairs, "map": preview,
            "max": int(np.abs(before.astype(np.int16) - after).max())}


def analyse_audio(cover: bytes, stego: bytes):
    before, rate = sf.read(io.BytesIO(cover), dtype="int16", always_2d=True)
    after, _ = sf.read(io.BytesIO(stego), dtype="int16", always_2d=True)
    if before.shape != after.shape or not before.size:
        return None
    changed = np.argwhere(before != after)
    first = before[:, 0].astype(np.int32)
    other = after[:, 0].astype(np.int32)
    size = max(1, len(first) // 600)
    wave = []
    for start in range(0, len(first), size):
        for name, data in (("Before", first), ("After", other)):
            part = data[start:start + size]
            wave.append({"Seconds": start / rate, "Version": name, "Low": int(part.min()), "High": int(part.max())})
    zoom_at = int(changed[0][0]) if len(changed) else 0
    zoom = [{"Sample": i, "Version": name, "Value": int(data[i])}
            for i in range(zoom_at, min(zoom_at + 40, len(first)))
            for name, data in (("Before", first), ("After", other))]
    pairs = [(f"sample {s}, channel {c + 1}", int(before[s, c]), int(after[s, c])) for s, c in changed[:6]]
    return {"changed": len(changed), "total": int(before.size), "pairs": pairs, "wave": wave, "zoom": zoom,
            "max": int(np.abs(before.astype(np.int32) - after).max())}


def read_frames(data: bytes, suffix: str, limit: int = 4):
    import cv2  # optional: only needed for the frame preview

    handle, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        capture = cv2.VideoCapture(path)
        frames = []
        while len(frames) < limit:
            ok, frame = capture.read()
            if not ok:
                break
            frames.append(frame[:, :, ::-1].copy())  # BGR to RGB
        capture.release()
        return frames
    finally:
        os.unlink(path)


def analyse_video(cover: bytes, stego: bytes, suffix: str):
    before, after = read_frames(cover, suffix), read_frames(stego, ".avi")
    frames = []
    for number, (a, b) in enumerate(zip(before, after), start=1):
        if a.shape != b.shape:
            return None
        difference = a.astype(np.float64) - b
        mse = float((difference ** 2).mean())
        marked = np.repeat((170 + a.mean(axis=2) / 3).astype(np.uint8)[:, :, None], 3, axis=2)
        changed = (a != b)
        marked[changed.any(axis=2)] = (217, 119, 6)
        frames.append({"number": number, "before": a, "after": b, "map": marked, "changed": int(changed.sum()),
                       "psnr": 10 * math.log10(255 ** 2 / mse) if mse else math.inf})
    return frames or None


def cached_analysis(key: str, function, *args):
    """Analyse once per result. Kept in this user's session only."""
    if key not in st.session_state:
        try:
            st.session_state[key] = function(*args)
        except Exception:
            st.session_state[key] = None
    return st.session_state[key]


def render_image_analysis(cover: bytes, stego: bytes) -> None:
    result = cached_analysis("img_analysis", analyse_image, cover, stego)
    with card("img_analysis"):
        st.markdown("### What changed in your image")
        if not result:
            st.caption("A before and after comparison isn't available for this file.")
            return
        a, b, c = st.columns(3)
        a.metric("Colour values changed", f"{result['changed']:,}")
        b.metric("Share of all values", f"{result['changed'] / result['total']:.3%}")
        c.metric("Largest change", f"{result['max']} of 255")
        left, right = st.columns(2, gap="medium")
        with left:
            st.image(result["map"], caption="Changed pixels in amber (measured from your two files)",
                     **stretch(st.image))
        with right:
            st.caption("The first changed values. The amber digit is the least significant bit.")
            values_table("Pixel", result["pairs"])


def render_audio_analysis(cover: bytes, stego: bytes) -> None:
    result = cached_analysis("aud_analysis", analyse_audio, cover, stego)
    with card("aud_analysis"):
        st.markdown("### Waveform before and after")
        if not result:
            st.caption("A before and after comparison isn't available for this file.")
            return
        a, b, c = st.columns(3)
        a.metric("Samples changed", f"{result['changed']:,}")
        b.metric("Share of all samples", f"{result['changed'] / result['total']:.3%}")
        c.metric("Largest change", f"{result['max']:,} step" + ("" if result["max"] == 1 else "s"))
        scale = alt.Scale(domain=["Before", "After"], range=["#155e63", "#d98f0b"])
        waves = (
            alt.Chart(alt.Data(values=result["wave"])).mark_area(opacity=.85)
            .encode(x=alt.X("Seconds:Q"), y=alt.Y("Low:Q", title=None, axis=alt.Axis(tickCount=3)), y2="High:Q",
                    color=alt.Color("Version:N", scale=scale, legend=None))
            .properties(height=150, width="container")
        )
        for col, name in zip(st.columns(2), ["Before", "After"]):
            with col:
                st.markdown(f"**{name}**")
                st.altair_chart(waves.transform_filter(alt.datum.Version == name), **stretch(st.altair_chart))
        st.caption("At full scale the two look alike. Below, 40 samples from the first change (first channel).")
        zoom = (
            alt.Chart(alt.Data(values=result["zoom"])).mark_line(point=True)
            .encode(x=alt.X("Sample:Q", scale=alt.Scale(zero=False)), y=alt.Y("Value:Q", scale=alt.Scale(zero=False)),
                    color=alt.Color("Version:N", scale=scale), strokeDash="Version:N",
                    tooltip=["Sample:Q", "Version:N", "Value:Q"])
            .properties(height=200)
        )
        st.altair_chart(zoom, **stretch(st.altair_chart))
        if result["pairs"]:
            values_table("Position", result["pairs"], bits=16)
        st.caption("Compared as 16-bit samples, so any format conversion is included in the differences.")


def render_video_analysis(cover: bytes, stego: bytes, suffix: str) -> None:
    frames = cached_analysis("vid_analysis", analyse_video, cover, stego, suffix)
    with card("vid_analysis"):
        st.markdown("### Frame by frame")
        if not frames:
            st.caption("Frame previews aren't available for this file (they need OpenCV to decode it).")
            return
        for col, frame in zip(st.columns(4), frames):
            with col:
                st.image(frame["before"], caption=f"Frame {frame['number']} before", **stretch(st.image))
                st.image(frame["after"], caption=f"Frame {frame['number']} after", **stretch(st.image))
                st.image(frame["map"], caption=f"{frame['changed']:,} values changed", **stretch(st.image))
                value = frame["psnr"]
                st.metric("Frame PSNR", "Identical" if math.isinf(value) else f"{value:.2f} dB")
        st.caption("Measured by this page on the first frames only, after decoding both files with OpenCV. "
                   "It is not a whole-video score, and decoder colour conversion can affect it.")


# -----------------------------------------------------------------------------
# Animated demonstrations (self-contained; sample data only, nothing is uploaded)
# -----------------------------------------------------------------------------
DEMO_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,"Segoe UI",sans-serif;color:#25393d;background:transparent;padding:2px}
.shell{background:#fff;border:1px solid #d6dcd7;border-radius:6px;padding:16px}
.top{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}
button,input,select{font:inherit;font-size:13px}
button{border:1px solid #c3ceca;background:#fff;color:#10262b;border-radius:4px;padding:7px 13px;cursor:pointer;font-weight:700;transition:.2s}
button:hover{border-color:#155e63;transform:translateY(-1px)}
button.main{background:#155e63;color:#fff;border:0}
button:focus-visible,input:focus-visible{outline:3px solid #e39b17}
input[type=text]{border:1px solid #c3ceca;border-radius:4px;padding:7px 10px;width:190px;color:#10262b}
label{font-size:12px;color:#586a6c;display:flex;gap:5px;align-items:center}
.tag{margin-left:auto;font-size:11px;font-weight:700;color:#155e63;background:#e8efed;padding:4px 10px;border-radius:3px}
.rail{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.node{flex:1 1 90px;border:2px solid #d6dcd7;border-radius:3px;padding:7px 4px;text-align:center;font-size:11.5px;color:#586a6c;background:#fff;transition:.35s;position:relative;cursor:pointer}
.node.done{border-color:#8da39f;color:#10262b;background:#e8efed}
.node.on{border-color:#155e63;background:#155e63;color:#fff;transform:translateY(-3px);box-shadow:0 8px 18px rgba(16,38,43,.2)}
.node:not(:last-child)::after{content:"";position:absolute;right:-7px;top:50%;width:7px;height:2px;background:#8da39f}
.bar{height:5px;border-radius:4px;background:#e8efed;overflow:hidden;margin-bottom:12px}
.bar i{display:block;height:100%;width:0;background:#155e63;transition:width .5s}
.stage{display:grid;grid-template-columns:1fr 1fr 1fr;gap:34px;align-items:stretch;min-height:270px}
.box{border:1px solid #d6dcd7;border-radius:4px;padding:11px;background:#fafbf9;position:relative;transition:.4s;min-width:0}
.box.on{border-color:#155e63;box-shadow:0 0 0 4px rgba(21,94,99,.14)}
.box h4{font-size:13px;color:#10262b;margin-bottom:8px}
.box:not(:last-child)::after{content:"";position:absolute;right:-31px;top:50%;width:28px;height:8px;margin-top:-4px;background:repeating-linear-gradient(90deg,#8da39f 0 6px,transparent 6px 11px);opacity:.3}
.box.flow::after{opacity:1;animation:march .5s linear infinite}
@keyframes march{to{background-position:11px 0}}
.tiles{display:flex;flex-wrap:wrap;gap:3px}
.t{min-width:22px;height:25px;padding:0 3px;display:grid;place-items:center;border-radius:5px;font:700 12px ui-monospace,Consolas,monospace;background:#e8efed;color:#10262b;animation:in .35s both}
.t.c{background:#10262b;color:#fff}
.t.tagb{background:#0f7a5a;color:#fff}
.t.bit{background:#e39b17;color:#3b2600;min-width:17px;height:21px}
.gap{width:100%;font-size:11px;color:#586a6c;margin:6px 0 2px}
@keyframes in{from{opacity:0;transform:scale(.3) translateY(-8px)}}
.lock{display:block;margin:4px auto 8px}
.shackle{transition:transform .6s}
.lock.open .shackle{transform:translateY(-7px) rotate(-18deg);transform-origin:30px 30px}
.key{display:block;margin:0 auto;opacity:0;transform:translateX(-40px);transition:.7s}
.key.show{opacity:1;transform:none}
.spin{animation:spin 3s linear infinite;transform-origin:30px 40px}
@keyframes spin{to{transform:rotate(360deg)}}
.pix{display:grid;grid-template-columns:repeat(6,1fr);gap:4px}
.px{aspect-ratio:1;border-radius:6px;display:grid;place-items:center;font:700 11px ui-monospace,monospace;color:#10262b;background:#e1e9e6;transition:.35s;position:relative}
.wave{display:flex;align-items:center;gap:3px;height:150px}
.wave .px{aspect-ratio:auto;flex:1;border-radius:4px;min-width:0;font-size:9px}
.vid{grid-template-columns:repeat(2,1fr);gap:8px}
.frame{border:3px solid #10262b;border-radius:8px;padding:3px;display:grid;grid-template-columns:repeat(3,1fr);gap:3px}
.px.hit{outline:3px solid #e39b17;background:#fde8b8;transform:scale(1.08)}
.fly{position:fixed;width:18px;height:20px;border-radius:5px;background:#e39b17;color:#3b2600;font:700 12px ui-monospace,monospace;display:grid;place-items:center;pointer-events:none;z-index:9;box-shadow:0 0 12px #e39b17}
.big{font:700 15px ui-monospace,Consolas,monospace;color:#10262b;overflow-wrap:anywhere;margin:6px 0}
.ok{color:#0f7a4f;font-weight:800;animation:in .5s both}.no{color:#b42318;font-weight:800;animation:shake .4s 2}
@keyframes shake{25%{transform:translateX(-5px)}75%{transform:translateX(5px)}}
.muted{font-size:11.5px;color:#586a6c;margin-top:6px;line-height:1.45}
.say{margin-top:12px;font-size:13.5px;line-height:1.5;min-height:42px;color:#10262b}
.pipe{position:relative;height:250px}
.pipe svg{position:absolute;inset:0;width:100%;height:100%}
.hub{position:absolute;width:100px;margin:-33px 0 0 -50px;height:66px;border:2px solid #c3ceca;border-radius:4px;background:#fff;display:grid;place-items:center;text-align:center;font-size:11.5px;font-weight:700;color:#586a6c;padding:4px;transition:.35s}
.hub.done{border-color:#8da39f;color:#10262b}
.hub.on{background:#155e63;color:#fff;border-color:transparent;transform:scale(1.14);box-shadow:0 0 0 8px rgba(21,94,99,.16)}
.path{fill:none;stroke:#8da39f;stroke-width:3;stroke-dasharray:8 7;animation:dash .7s linear infinite}
@keyframes dash{to{stroke-dashoffset:-15}}
.packet{position:absolute;padding:5px 9px;border-radius:4px;font:700 12px ui-monospace,monospace;transform:translate(-50%,-50%);white-space:nowrap;background:#e8efed;color:#10262b;transition:left 1.1s ease-in-out,top 1.1s ease-in-out,background .4s;box-shadow:0 5px 14px rgba(21,28,79,.25);z-index:3}
@media(max-width:700px){.stage{grid-template-columns:1fr;gap:24px}.box:not(:last-child)::after{display:none}.tag{margin-left:0}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body><div class="shell">
<div class="top">
 <button class="main" id="play">Pause</button><button id="next">Next step</button><button id="restart">Replay</button>
 <span id="extra" style="display:contents"></span>
 <span class="tag">Educational simulation with sample data</span>
</div>
<div class="rail" id="rail"></div><div class="bar"><i id="bar"></i></div>
<div id="view"></div>
<div class="say" id="say" aria-live="polite"></div>
</div>
<script>
const MODE="__MODE__";
const calm=matchMedia("(prefers-reduced-motion: reduce)").matches;
const $=id=>document.getElementById(id);
let text="MEET AT NOON",carrier="image",wrong=false,step=0,playing=!calm,timer=null,run=0;
const esc=s=>s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const bytes=()=>Array.from(new TextEncoder().encode(text||" ")).slice(0,24);
// Made-up scramble for illustration only. This is NOT AES.
const fake=()=>bytes().map((b,i)=>(b*73+i*151+89)%256);
const hex=n=>n.toString(16).padStart(2,"0");
const bits=()=>fake().slice(0,2).flatMap(b=>b.toString(2).padStart(8,"0").split("").map(Number));
const tiles=(list,cls)=>list.map((v,i)=>`<span class="t ${cls||""}" style="animation-delay:${i*45}ms">${v}</span>`).join("");
const lock=(open,spin)=>`<svg class="lock ${open?"open":""}" width="60" height="66" viewBox="0 0 60 66" aria-label="lock"><path class="shackle" d="M18 32V20a12 12 0 0 1 24 0v12" fill="none" stroke="#10262b" stroke-width="6"/><rect x="8" y="30" width="44" height="32" rx="8" fill="#155e63"/><g class="${spin?"spin":""}" style="transform-origin:30px 46px"><circle cx="30" cy="46" r="7" fill="none" stroke="#fff" stroke-width="3" stroke-dasharray="9 5"/></g></svg>`;
const key=show=>`<svg class="key ${show?"show":""}" width="90" height="28" viewBox="0 0 90 28" aria-label="key"><circle cx="14" cy="14" r="10" fill="none" stroke="#b97d0a" stroke-width="5"/><path d="M24 14h60M70 14v10M82 14v8" stroke="#b97d0a" stroke-width="5" fill="none"/></svg>`;
const box=(title,body,on,flow)=>`<div class="box ${on?"on":""} ${flow?"flow":""}"><h4>${title}</h4>${body}</div>`;

const BASE=[201,120,57,88,143,66,210,35,97,174,52,129,240,18,75,160];
function carrierView(written,hitFrom){
  const b=bits(),values=BASE.map((v,i)=>i<written?(v&254)|b[i]:v);
  const cell=(v,i,style)=>`<span class="px ${i<written&&hitFrom?"hit":""}" data-i="${i}" style="${style||""}">${v}</span>`;
  if(carrier==="audio")return `<div class="wave">${values.map((v,i)=>cell(v,i,`height:${25+BASE[i]/3}%`)).join("")}</div>`;
  if(carrier==="video")return `<div class="pix vid">${[0,1,2,3].map(f=>`<div><div class="frame">${values.slice(f*4,f*4+4).map((v,j)=>cell(v,f*4+j)).join("")}</div><div class="muted">Frame ${f+1}</div></div>`).join("")}</div>`;
  return `<div class="pix" style="grid-template-columns:repeat(4,1fr)">${values.map((v,i)=>cell(v,i)).join("")}</div>`;
}
const unit={image:"pixel colour values",audio:"audio samples",video:"values in video frames"};

function fly(from,to,bit,delay){
  if(!from||!to||calm)return;
  const a=from.getBoundingClientRect(),z=to.getBoundingClientRect(),el=document.createElement("span");
  el.className="fly";el.textContent=bit;el.style.left=a.left+"px";el.style.top=a.top+"px";el.style.opacity=0;
  document.body.appendChild(el);
  el.animate([{opacity:1,transform:"translate(0,0)"},{opacity:1,transform:`translate(${(z.left-a.left)/2}px,${(z.top-a.top)/2-40}px) scale(1.5)`},{opacity:.2,transform:`translate(${z.left-a.left}px,${z.top-a.top}px)`}],{duration:900,delay,easing:"ease-in-out",fill:"forwards"}).onfinish=()=>el.remove();
}

const SCENES={
encrypt:{steps:["Plaintext","Key","AES-256-GCM","Ciphertext","Encrypted payload"],
 say:["Readable plaintext, split into bytes. AES works on 16-byte blocks, shown as groups.",
  "Your Key is turned into a 256-bit encryption key.",
  "The blocks pass through AES-256-GCM, locked with the derived key.",
  "Out comes ciphertext: the same length, but unreadable. GCM also produces an authentication tag.",
  "The encrypted payload is the ciphertext plus the values needed to check and decrypt it. This payload is what gets hidden."],
 draw(s){const b=bytes(),groups=[];for(let i=0;i<b.length;i+=16)groups.push(b.slice(i,i+16));
  const plain=groups.map((g,n)=>`<div class="gap">Block ${n+1}</div>`+tiles(g.map(v=>esc(String.fromCharCode(v<127?v:183))))).join("");
  return `<div class="stage">${box("Plaintext",`<div class="tiles" id="src">${plain}</div>`,s===0,s>=1)}
  ${box("Encryption stage",lock(s<2,s===2)+key(s>=1)+`<div class="muted" style="text-align:center">AES-256-GCM</div>`,s===1||s===2,s>=2)}
  ${box(s<4?"Ciphertext":"Encrypted payload",s<3?`<div class="muted">Waiting for encrypted blocks</div>`:
   `<div class="tiles" id="dst">${s===4?'<div class="gap">Nonce (example)</div>'+tiles(["a7","1c","e4","…"],"tagb"):""}<div class="gap">Ciphertext (made up)</div>${tiles(fake().map(hex),"c")}<div class="gap">Authentication tag (made up)</div>${tiles(["5e","b2","09","…"],"tagb")}</div>`,s>=3)}</div>`},
 after(s){if(s===2){const a=document.querySelectorAll("#src .t"),z=document.querySelector(".lock");a.forEach((t,i)=>fly(t,z,t.textContent,i*50))}}},
embed:{steps:["Original carrier","Secret payload","Embedding","Stego file"],
 say:["The original carrier holds ordinary values.",
  "The secret payload is already encrypted. It is written out as bits.",
  "Each bit replaces the last bit of one carrier value, so a value moves by 1 at most. Real position order is set by the backend module.",
  "The stego file looks and sounds like the original. It is saved in a lossless format so the bits survive."],
 draw(s){const after=BASE.map((v,i)=>(v&254)|bits()[i]),n=BASE.filter((v,i)=>v!==after[i]).length;
  return `<div class="stage">${box("Original carrier",carrierView(0),s===0,s>=1)}
  ${box("Secret payload",s<1?`<div class="muted">Not added yet</div>`:`<div class="tiles" id="src">${tiles(bits(),"bit")}</div><div class="muted">First 16 bits of the sample ciphertext</div>`,s===1,s>=2)}
  ${box(s<3?"Embedding":"Stego file",(s<2?`<div class="muted">Bits will land in these ${unit[carrier]}</div>`:"")+`<div id="dst">${carrierView(s>=2?16:0,s>=2)}</div>`+
   (s===3?`<div class="ok">✓ ${carrier==="image"?"PNG":carrier==="audio"?"PCM WAV":"FFV1 AVI"} stego file</div><div class="muted">${n} of 16 sample values changed; the rest already ended in the right bit.</div>`:""),s>=2)}</div>`},
 after(s){if(s===2){const a=document.querySelectorAll("#src .t"),z=document.querySelectorAll("#dst .px");z.forEach((c,i)=>{const value=c.textContent,hit=c.className;c.textContent=BASE[i];c.className="px";fly(a[i],c,bits()[i],i*110);setTimeout(()=>{c.textContent=value;c.className=hit},calm?0:i*110+850)})}}},
extract:{steps:["Stego file","Read bits","Rebuild bytes","Check tag","Recovered data"],
 say:["The stego file enters extraction.","The last bit of each value is read back.","Bits are regrouped into bytes, giving back the encrypted payload.",
  "GCM checks the authentication tag using the key derived from your Key.","Decryption releases the original data only if the check passes."],
 draw(s){const good=!wrong;
  return `<div class="stage">${box("Stego file",carrierView(16,s>=1),s<=1,s>=1)}
  ${box("Recovered payload",s<1?`<div class="muted">Nothing read yet</div>`:`<div class="tiles" id="dst">${tiles(bits(),"bit")}</div>${s>=2?`<div class="gap">As bytes (hex)</div><div class="tiles">${tiles(fake().slice(0,2).map(hex),"c")}<span class="t c">…</span></div>`:""}`,s===1||s===2,s>=3)}
  ${box("AES-256-GCM decryption",s<3?`<div class="muted">Waiting for the payload</div>`:lock(s===4&&good,s===3)+key(true)+(s===4?(good?`<div class="ok">✓ Tag verified</div><div class="big">${esc(text||" ")}</div><div class="muted">Recovered data</div>`:`<div class="no">✕ Authentication failed</div><div class="muted">Wrong Key or altered data: nothing is released.</div>`):""),s>=3)}</div>`},
 after(s){if(s===1){const a=document.querySelectorAll(".box .px"),z=document.querySelectorAll("#dst .t");z.forEach((t,i)=>{t.style.visibility="hidden";fly(a[i],t,t.textContent,i*100);setTimeout(()=>t.style.visibility="",calm?0:i*100+850)})}}},
pipeline:{steps:["Upload","AES encryption","Steganographic embedding","Stego file","Extraction","AES decryption","Recovered data"],
 say:["You upload a carrier and a secret.","The secret is encrypted with AES-256-GCM.","Encrypted bits are hidden inside the carrier.","The result is a normal-looking media file you can share.","The hidden bits are read back from it.","The tag is checked and the payload decrypted.","You get the original data back."],
 draw(s){return `<div class="pipe"><svg viewBox="0 0 100 100" preserveAspectRatio="none"><path class="path" vector-effect="non-scaling-stroke" d="M12 24H88V76H36"/></svg>${POS.map((p,i)=>`<div class="hub ${i<s?"done":""} ${i===s?"on":""}" style="left:${p[0]}%;top:${p[1]}%">${this.steps[i]}</div>`).join("")}<div class="packet" id="packet"></div></div>`},
 after(s){const p=$("packet"),from=POS[Math.max(0,s-1)],to=POS[s],word=esc((text||" ").slice(0,12)),cipher=fake().slice(0,4).map(hex).join(" ");
  const look=[[word,"#e8efed"],[cipher,"#cfe0dd"],["image + 101101","#fde8b8"],["stego file","#e1e9e6"],["101101…","#fde8b8"],[cipher,"#cfe0dd"],["✓ "+word,"#c9f2de"]][s];
  const place=(q)=>{p.style.left=q[0]+"%";p.style.top=(q[1]+(q[1]<50?22:-22))+"%"};
  p.style.transition="none";place(from);p.innerHTML=look[0];p.style.background=look[1];p.getBoundingClientRect();p.style.transition="";place(to)}}
};
const POS=[[12,24],[37,24],[63,24],[88,24],[88,76],[62,76],[36,76]];
const scene=SCENES[MODE];
function show(){
  run++;document.querySelectorAll(".fly").forEach(e=>e.remove());
  $("rail").innerHTML=scene.steps.map((n,i)=>`<button class="node ${i<step?"done":""} ${i===step?"on":""}" data-s="${i}">${n}</button>`).join("");
  $("bar").style.width=(step+1)/scene.steps.length*100+"%";
  $("view").innerHTML=scene.draw(step);
  $("say").textContent=scene.say[step];
  scene.after(step);
  $("play").textContent=playing?"Pause":"Play";
  clearTimeout(timer);
  if(playing)timer=setTimeout(()=>{step=(step+1)%scene.steps.length;show()},step===scene.steps.length-1?5000:3600);
}
$("rail").onclick=e=>{const n=e.target.closest("[data-s]");if(n){step=+n.dataset.s;playing=false;show()}};
$("play").onclick=()=>{playing=!playing;show()};
$("next").onclick=()=>{playing=false;step=(step+1)%scene.steps.length;show()};
$("restart").onclick=()=>{step=0;playing=true;show()};
const extra=$("extra");
extra.innerHTML=`<label>Sample text <input type="text" id="txt" maxlength="24" value="${text}"></label>`+
 (MODE==="embed"||MODE==="extract"?`<label>Carrier <select id="car"><option value="image">Image</option><option value="audio">Audio</option><option value="video">Video</option></select></label>`:"")+
 (MODE==="extract"?`<label><input type="checkbox" id="bad"> Try a wrong Key</label>`:"");
$("txt").oninput=e=>{text=e.target.value;show()};
if($("car"))$("car").onchange=e=>{carrier=e.target.value;step=0;show()};
if($("bad"))$("bad").onchange=e=>{wrong=e.target.checked;step=scene.steps.length-1;playing=false;show()};
show();
</script></body></html>"""


def animated_demo(mode: str) -> None:
    with st.container(key=f"demo_frame_{mode}"):  # a fresh frame per demo, so its height fits
        embed_html(DEMO_HTML.replace("__MODE__", mode), height=640)


# -----------------------------------------------------------------------------
# Navigation callbacks
# -----------------------------------------------------------------------------
def navigate_to(page_name: str, tab: str = "embed") -> None:
    """Set the sidebar navigation before Streamlit reruns the app."""
    st.session_state["main_navigation"] = page_name
    st.session_state["media_tab"] = tab


def reset_media_tab() -> None:
    st.session_state.pop("media_tab", None)


def open_auth(view: str) -> None:
    navigate_to("Dashboard")
    st.session_state["dashboard_auth_view"] = view


def close_auth() -> None:
    st.session_state.pop("dashboard_auth_view", None)


def media_tabs():
    """Return (embed_tab, extract_tab), opening Extract when the dashboard asked for it."""
    labels = [":material/lock: Embed Content", ":material/lock_open: Extract Content"]
    open_extract = st.session_state.get("media_tab") == "extract"
    if "default" in inspect.signature(st.tabs).parameters:
        return st.tabs(labels, default=labels[1] if open_extract else labels[0])
    if open_extract:  # older Streamlit can't preselect a tab, so list Extract first
        extract_tab, embed_tab = st.tabs(labels[::-1])
        return embed_tab, extract_tab
    return st.tabs(labels)


# -----------------------------------------------------------------------------
# Dashboard
# -----------------------------------------------------------------------------
LENS_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;margin:0;padding:0}body{font-family:system-ui,"Segoe UI",sans-serif;color:#10262b;background:transparent}
figure{background:#10262b;padding:10px;border-radius:6px}
canvas{display:block;width:100%;touch-action:none;cursor:crosshair}
figcaption{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;color:#dbe5e3;font-size:12.5px;padding:10px 2px 0;line-height:1.5}
b{color:#e39b17}
p{font-size:12.5px;color:#586a6c;margin-top:9px;line-height:1.5}
</style></head><body>
<figure><canvas id="c" width="560" height="360" tabindex="0" aria-label="Sample picture with a magnifier showing hidden bits. Use arrow keys to move it."></canvas>
<figcaption><span id="read"></span><span><b>&#9632;</b> value changed to hide a bit</span></figcaption></figure>
<p>The picture looks untouched. Move the magnifier to see which values changed. A sample drawn in your browser, not one of your files.</p>
<script>
const c=document.getElementById("c"),g=c.getContext("2d"),W=c.width,H=c.height;
const src=document.createElement("canvas");src.width=W;src.height=H;const s=src.getContext("2d",{willReadFrequently:true});
const sky=s.createLinearGradient(0,0,0,H);sky.addColorStop(0,"#27515c");sky.addColorStop(.65,"#d9b98a");s.fillStyle=sky;s.fillRect(0,0,W,H);
s.fillStyle="#f3dfae";s.beginPath();s.arc(405,135,42,0,7);s.fill();
[["#5d7f7c",215,36,.017],["#355b5c",262,30,.024],["#173a40",305,20,.032]].forEach(([col,base,amp,f],n)=>{s.fillStyle=col;s.beginPath();s.moveTo(0,H);for(let x=0;x<=W;x+=4)s.lineTo(x,base+Math.sin(x*f+n*2)*amp+Math.sin(x*f*2.7)*amp/3);s.lineTo(W,H);s.fill()});
const before=s.getImageData(0,0,W,H),after=s.createImageData(W,H);after.data.set(before.data);
const msg=new TextEncoder().encode("MEET AT NOON ");let n=0;
for(let i=0;i<after.data.length;i++){if(i%4===3)continue;const bit=(msg[(n>>3)%msg.length]>>(7-(n&7)))&1;after.data[i]=(after.data[i]&254)|bit;n++}
s.putImageData(after,0,0);
let x=300,y=190,touched=false,t=0;
function draw(){
  g.imageSmoothingEnabled=false;g.drawImage(src,0,0);
  const N=7,cell=24,size=N*cell,px=Math.max(0,Math.min(W-N,Math.round(x)-3)),py=Math.max(0,Math.min(H-N,Math.round(y)-3));
  const lx=Math.max(4,Math.min(W-size-4,x-size/2)),ly=Math.max(4,Math.min(H-size-4,y-size/2));
  g.fillStyle="#10262b";g.fillRect(lx-3,ly-3,size+6,size+6);
  let changed=0;
  for(let j=0;j<N;j++)for(let i=0;i<N;i++){const k=((py+j)*W+px+i)*4,a=after.data,b=before.data,d=a[k+2]!==b[k+2];if(d)changed++;
    g.fillStyle=d?"#e39b17":`rgb(${a[k]},${a[k+1]},${a[k+2]})`;g.fillRect(lx+i*cell,ly+j*cell,cell-1,cell-1);
    g.fillStyle=d?"#2c1d00":(a[k]+a[k+1]+a[k+2]>380?"#10262b":"#fff");g.font="11px monospace";g.textAlign="center";g.textBaseline="middle";g.fillText(a[k+2],lx+i*cell+cell/2,ly+j*cell+cell/2)}
  const k=((py+3)*W+px+3)*4+2;
  document.getElementById("read").textContent=`Centre pixel, blue: ${before.data[k]} before, ${after.data[k]} after. ${changed} of 49 changed here.`;
}
function move(e){const r=c.getBoundingClientRect();x=(e.clientX-r.left)*W/r.width;y=(e.clientY-r.top)*H/r.height;touched=true;draw()}
c.onpointermove=move;c.onpointerdown=move;
c.onkeydown=e=>{const d={ArrowLeft:[-6,0],ArrowRight:[6,0],ArrowUp:[0,-6],ArrowDown:[0,6]}[e.key];if(d){e.preventDefault();touched=true;x=Math.max(0,Math.min(W,x+d[0]));y=Math.max(0,Math.min(H,y+d[1]));draw()}};
draw();
if(!matchMedia("(prefers-reduced-motion: reduce)").matches)(function drift(){if(touched)return;t+=.006;x=290+Math.sin(t)*150;y=200+Math.sin(t*1.7)*75;draw();requestAnimationFrame(drift)})();
</script></body></html>"""


def render_dashboard(auth=None):
    copy_col, lens_col = st.columns([1, 1.08], gap="large")
    with copy_col:
        render_html(
            '<div class="hero-title">Hide a message where nobody thinks to look.</div>'
            '<div class="hero-text">MediaVault encrypts your text or file, then tucks it inside an ordinary '
            'image, audio clip or video. Only someone with your Key can bring it back.</div>'
        )
        hide_col, extract_col = st.columns(2)
        hide_col.button(
            "Start Hiding Data", key="hero_hide", type="primary",
            on_click=navigate_to, args=("Image", "embed"), **stretch(st.button),
        )
        extract_col.button(
            "Extract Hidden Data", key="hero_extract",
            on_click=navigate_to, args=("Image", "extract"), **stretch(st.button),
        )
        watch_col, measure_col = st.columns(2)
        watch_col.button("Watch how it works", key="hero_watch",
                         on_click=navigate_to, args=("Animations",), **stretch(st.button))
        measure_col.button("Compare capacity", key="hero_capacity",
                           on_click=navigate_to, args=("Capacity",), **stretch(st.button))
        if current_user is None and auth is not None:
            login_col, register_col = st.columns(2)
            login_col.button("Login", key="hero_login", on_click=open_auth, args=("login",), **stretch(st.button))
            register_col.button("Register", key="hero_register", on_click=open_auth, args=("register",),
                                **stretch(st.button))
            st.caption("No account needed for the steganography tools. Sign in to keep history and private files.")
        else:
            st.caption("You are signed in. History and private storage are available in the sidebar.")
    with lens_col:
        embed_html(LENS_HTML, height=470)

    if current_user is None and auth is not None and st.session_state.get("dashboard_auth_view"):
        with card("auth"):
            title_col, close_col = st.columns([4, 1])
            with title_col:
                registering = st.session_state["dashboard_auth_view"] == "register"
                st.markdown("### Create your account" if registering else "### Log in to your account")
                st.caption("Optional. You can close this and keep using the tools as a guest.")
            close_col.button("Close", key="auth_close", on_click=close_auth, **stretch(st.button))
            render_auth(auth)

    section_title("Choose a carrier", "Hide data in a file you already have, or recover data from one.")
    carriers = [
        ("Image", "image", "Pixel colour values hold the payload. Preview the picture before and after.",
         "Saves as PNG<br>Quality measured by PSNR"),
        ("Audio", "audio", "Audio samples hold the payload. Listen to both versions and compare waveforms.",
         "Saves as PCM WAV<br>Quality measured by SNR"),
        ("Video", "video", "Frame pixel values hold the payload. Inspect sampled frames after embedding.",
         "Saves as lossless FFV1 AVI<br>MP4, MOV or AVI input"),
    ]
    with st.container(key="carriers"):
        for name, icon_name, text, meta in carriers:
            with st.container(key=f"carrier_{name.lower()}"):
                name_col, text_col, meta_col, button_col = st.columns([1.1, 2.4, 1.7, 1.3])
                with name_col:
                    render_html(f'<div class="carrier-name">{icon(icon_name)}{name}</div>')
                with text_col:
                    render_html(f'<div class="carrier-text">{text}</div>')
                with meta_col:
                    render_html(f'<div class="carrier-meta">{meta}</div>')
                button_col.button(f"Open {name} Tools", key=f"dashboard_open_{name.lower()}",
                                  on_click=navigate_to, args=(name,), **stretch(st.button))

    section_title("Security workflow", "Your content is encrypted first, then hidden. Point at a step for detail.")
    flow = [
        ("Choose media", "Image, audio or video", "Your file is checked by the upload validation before use."),
        ("Encrypt", "AES-256-GCM", "The payload is encrypted and authenticated before it goes near the carrier."),
        ("Hide", "Inside the carrier", "Encrypted bits replace the lowest bits of carrier values."),
        ("Save", "Lossless output", "PNG, PCM WAV or FFV1 AVI keep every bit intact."),
        ("Recover", "With the same Key", "A wrong Key or altered data fails authentication."),
    ]
    render_html('<div class="flow">' + "".join(
        f'<div class="flow-step" tabindex="0" style="--d:{n * 1.5}s"><div class="flow-title">{n + 1}. {title}</div>'
        f'<div class="flow-desc">{short}</div><div class="flow-more">{more}</div></div>'
        for n, (title, short, more) in enumerate(flow)
    ) + "</div>")

    # Figures appear only once there is something real to show.
    session = st.session_state.get("mv_session", {"embeds": 0, "extracts": 0, "payload": 0})
    measured = st.session_state.get("mv_capacity", {})
    if session["embeds"] or session["extracts"] or measured:
        section_title("This session", "Measured from your own files since you opened the app.")
        stat_tiles([
            ("Successful embeds", session["embeds"]),
            ("Successful extractions", session["extracts"]),
            ("Payload bytes hidden", session["payload"]),
            ("Carrier types measured", len(measured)),
        ])
        capacity_col, quality_col = st.columns(2, gap="medium")
        with capacity_col, card("dash_capacity"):
            st.markdown("### Capacity")
            if measured:
                capacity_chart({media: item["bytes"] for media, item in measured.items()})
                st.caption("Latest file of each type: " + ", ".join(item["file"] for item in measured.values()))
            else:
                st.caption("Upload a cover file to chart its capacity.")
        with quality_col, card("dash_quality"):
            st.markdown("### Quality")
            quality_charts()

    section_title("Protection details")
    facts = [
        ("Encryption", "AES-256-GCM authenticated encryption"),
        ("Key handling", "Key-derived encryption key"),
        ("Image output", "PNG"),
        ("Audio output", "PCM WAV"),
        ("Video output", "Lossless FFV1 AVI"),
    ]
    render_html('<div class="facts">' + "".join(
        f'<div class="fact"><div class="fact-k">{k}</div><div class="fact-v">{v}</div></div>' for k, v in facts
    ) + "</div>")

    # Personal activity is shown only to an authenticated account owner.
    if current_user is not None:
        section_title("Recent activity", "Your five latest operations.")
        try:
            recent_rows = HistoryRepository(db_session).for_user(
                current_user.id, current_user.id, current_user.role
            )
            if recent_rows:
                succeeded = sum(1 for row in recent_rows if row.success)
                stat_tiles([
                    ("Operations in your history", len(recent_rows)),
                    ("Successful", succeeded),
                    ("Failed", len(recent_rows) - succeeded),
                    ("Media types used", len({row.media_type for row in recent_rows})),
                ])
                counts = {}
                for row in recent_rows:
                    group = (row.media_type.title(), "Success" if row.success else "Failure")
                    counts[group] = counts.get(group, 0) + 1
                activity = (
                    alt.Chart(alt.Data(values=[{"Media": m, "Status": s, "Operations": n}
                                               for (m, s), n in counts.items()]))
                    .mark_bar()
                    .encode(y=alt.Y("Media:N", title=None), x=alt.X("Operations:Q", axis=alt.Axis(tickMinStep=1)),
                            color=alt.Color("Status:N", scale=alt.Scale(domain=["Success", "Failure"],
                                                                        range=["#155e63", "#b4432f"])),
                            tooltip=["Media:N", "Status:N", "Operations:Q"])
                    .properties(height=170)
                )
                st.altair_chart(activity, **stretch(st.altair_chart))
                recent_data = [
                    {
                        "Media": row.media_type.title(),
                        "Operation": row.operation_type.title(),
                        "Algorithm": row.algorithm,
                        "Status": "Success" if row.success else "Failure",
                        "Time": row.timestamp,
                    }
                    for row in recent_rows[:5]
                ]
                st.dataframe(recent_data, hide_index=True, **stretch(st.dataframe))
            else:
                st.caption("Your processing activity will appear here after your first operation.")
        except Exception:
            st.info("Recent activity is temporarily unavailable.")


# -----------------------------------------------------------------------------
# Image
# -----------------------------------------------------------------------------
def render_image_page():
    render_hero("Image Steganography", "Embed encrypted content in an image or recover it from a stego PNG. Output: PNG.", "image")
    embed_tab, extract_tab = media_tabs()

    with embed_tab:
        cover_col, settings_col = st.columns([1.05, 1], gap="medium")
        st.session_state.pop("img_cap_current", None)
        with cover_col, card("img_carrier"):
            step_header(1, "Choose a cover image", "Drag and drop, or browse your files")
            up = st.file_uploader("Cover image", type=image_input_types, key="img_cover")
            upload_info(image_input_types)
            raw = up.getvalue() if up else None
            if up and check_selected_media(up, raw):
                try:
                    st.image(raw, caption="Selected carrier", **stretch(st.image))
                    capacity = image_capacity_bytes(Image.open(io.BytesIO(raw)))
                    st.metric("Estimated payload capacity", format_bytes(capacity))
                    record_capacity("Image", up.name, capacity)
                    st.session_state["img_cap_current"] = capacity
                except Exception as exc:
                    st.error(f"Cannot inspect image: {exc}")
        with settings_col, card("img_secret"):
            step_header(2, "Add your secret", "Text or a file, protected with your Key")
            secret, _ = get_secret("img")
            if up and secret and st.session_state.get("img_cap_current"):
                capacity_usage(len(secret), st.session_state["img_cap_current"])
            password = st.text_input("Encryption Key", type="password", key="img_pw")
            st.caption("Use a strong Key and keep it. You need the same Key to extract.")
            if st.button("Encrypt and Embed", key="img_encode", type="primary",
                         icon=":material/lock:", **stretch(st.button)):
                if not up or secret is None or not secret or not password:
                    st.error("Select a cover image, provide non-empty payload content, and enter a Key.")
                else:
                    st.session_state.pop("img_stego_result", None)
                    st.session_state.pop("img_analysis", None)
                    try:
                        with st.spinner("Encrypting and embedding data into the image..."):
                            validate_media_upload(up, raw)
                            with working(["Validate", "Encrypt", "Embed", "Write PNG"]):
                                out = run_media_processor(
                                    lambda: encode_image(raw, secret, password),
                                    media_type="image",
                                    operation_type="encode",
                                    carrier_format="PNG",
                                    carrier_size=len(raw),
                                    payload_size=len(secret),
                                    postprocessor=lambda stego: {"psnr_db": image_psnr(raw, stego)},
                                )
                        st.session_state["img_psnr_result"] = image_psnr(raw, out)
                        st.session_state["img_stego_result"] = out
                        st.session_state["img_cover_bytes"] = raw
                        record_operation("embeds", len(secret))
                        record_quality("Image", "PSNR", st.session_state["img_psnr_result"], up.name)
                        st.success("Encrypted payload embedded successfully.")
                    except Exception as exc:
                        st.error(str(exc))

        if st.session_state.get("img_stego_result"):
            with card("img_result"):
                step_header(3, "Your stego image", "Download it without editing or converting it")
                result = st.session_state["img_stego_result"]
                preview_col, info_col = st.columns([1.4, 1], gap="medium")
                with preview_col:
                    st.image(result, caption="Generated stego PNG", **stretch(st.image))
                with info_col:
                    st.metric("Image quality (PSNR)", f"{st.session_state['img_psnr_result']:.2f} dB")
                    st.metric("Output file size", format_bytes(len(result)))
                    st.download_button(
                        "Download stego PNG", result, "stego_image.png", "image/png",
                        key="img_download", type="primary", **stretch(st.download_button),
                    )
                    save_to_private_storage("img", "stego_image.png", result)
            if st.session_state.get("img_cover_bytes"):
                render_image_analysis(st.session_state["img_cover_bytes"], result)

    with extract_tab, card("img_extract"):
        step_header(1, "Recover hidden content", "Upload the stego PNG and enter its Key")
        stego = st.file_uploader("Stego image", type=["png"], key="img_extract")
        upload_info(["png"])
        if stego:
            check_selected_media(stego, stego.getvalue())
        epw = st.text_input("Decryption Key", type="password", key="img_epw")
        if st.button("Extract and Decrypt", key="img_decode", type="primary",
                     icon=":material/lock_open:", **stretch(st.button)):
            st.session_state.pop("img_extracted", None)
            try:
                if not stego or not epw:
                    raise ValueError("Select a stego PNG and enter its Key.")
                with st.spinner("Reading embedded data and authenticating payload..."):
                    validate_media_upload(stego, stego.getvalue())
                    with working(["Read", "Extract", "Authenticate", "Decrypt"]):
                        data = run_media_processor(
                            lambda: decode_image(stego.getvalue(), epw),
                            media_type="image",
                            operation_type="decode",
                            carrier_format="PNG",
                            carrier_size=len(stego.getvalue()),
                            payload_size=None,
                        )
                st.session_state["img_extracted"] = data
                record_operation("extracts")
            except Exception as exc:
                st.error(f"Extraction failed. {exc}")
        if st.session_state.get("img_extracted") is not None:
            download_secret(st.session_state["img_extracted"], "extracted_secret.bin", "img_secret_download")


# -----------------------------------------------------------------------------
# Audio
# -----------------------------------------------------------------------------
def render_audio_page():
    render_hero("Audio Steganography", "Hide encrypted data in audio samples and recover it from a stego file. Output: PCM WAV.", "audio")
    if not audio_input_types:
        st.warning("No supported audio input formats were detected by the installed libsndfile build.")
    embed_tab, extract_tab = media_tabs()

    with embed_tab:
        cover_col, settings_col = st.columns([1.05, 1], gap="medium")
        st.session_state.pop("aud_cap_current", None)
        with cover_col, card("aud_carrier"):
            step_header(1, "Choose cover audio", "Drag and drop, or browse your files")
            up = st.file_uploader("Cover audio", type=audio_input_types or None, key="aud_cover")
            upload_info(audio_input_types)
            if "mp3" not in audio_input_types:
                st.caption("MP3 support depends on the installed libsndfile build.")
            raw = up.getvalue() if up else None
            if up and check_selected_media(up, raw):
                audio_format = up.name.rsplit(".", 1)[-1].lower()
                st.audio(raw, format=audio_mime_types.get(audio_format, "audio/wav"))
                try:
                    capacity = audio_capacity_bytes(raw)
                    st.metric("Estimated payload capacity", format_bytes(capacity))
                    record_capacity("Audio", up.name, capacity)
                    st.session_state["aud_cap_current"] = capacity
                except Exception as exc:
                    st.error(f"Cannot read this audio format: {exc}")
        with settings_col, card("aud_secret"):
            step_header(2, "Add your secret", "Text or a file, protected with your Key")
            secret, _ = get_secret("aud")
            if up and secret and st.session_state.get("aud_cap_current"):
                capacity_usage(len(secret), st.session_state["aud_cap_current"])
            password = st.text_input("Encryption Key", type="password", key="aud_pw")
            st.caption("Use a strong Key and keep it. You need the same Key to extract.")
            if st.button("Encrypt and Embed", key="aud_encode", type="primary",
                         icon=":material/lock:", **stretch(st.button)):
                if not up or secret is None or not secret or not password:
                    st.error("Select cover audio, provide non-empty payload content, and enter a Key.")
                else:
                    st.session_state.pop("aud_stego_result", None)
                    st.session_state.pop("aud_analysis", None)
                    try:
                        with st.spinner("Encrypting payload and processing audio samples..."):
                            validate_media_upload(up, raw)
                            with working(["Validate", "Encrypt", "Embed", "Write WAV"]):
                                out = run_media_processor(
                                    lambda: encode_audio(raw, secret, password),
                                    media_type="audio",
                                    operation_type="encode",
                                    carrier_format="WAV",
                                    carrier_size=len(raw),
                                    payload_size=len(secret),
                                    postprocessor=lambda stego: {"snr_db": audio_snr_db(raw, stego)},
                                )
                        st.session_state["aud_snr_result"] = audio_snr_db(raw, out)
                        st.session_state["aud_stego_result"] = out
                        st.session_state["aud_cover_bytes"] = raw
                        record_operation("embeds", len(secret))
                        record_quality("Audio", "SNR", st.session_state["aud_snr_result"], up.name)
                        st.success("Encrypted payload embedded successfully.")
                    except Exception as exc:
                        st.error(str(exc))

        if st.session_state.get("aud_stego_result"):
            with card("aud_result"):
                step_header(3, "Your stego audio", "Download it without editing or converting it")
                result = st.session_state["aud_stego_result"]
                st.audio(result, format="audio/wav")
                snr_col, size_col = st.columns(2)
                snr_col.metric("Audio quality (SNR)", f"{st.session_state['aud_snr_result']:.2f} dB")
                size_col.metric("Output file size", format_bytes(len(result)))
                st.download_button(
                    "Download PCM WAV", result, "stego_audio.wav", "audio/wav",
                    key="aud_download", type="primary", **stretch(st.download_button),
                )
                save_to_private_storage("aud", "stego_audio.wav", result)
            if st.session_state.get("aud_cover_bytes"):
                render_audio_analysis(st.session_state["aud_cover_bytes"], result)

    with extract_tab, card("aud_extract"):
        step_header(1, "Recover hidden content", "Upload the stego WAV and enter its Key")
        stego = st.file_uploader("Stego audio", type=["wav"], key="aud_extract")
        upload_info(["wav"])
        if stego and check_selected_media(stego, stego.getvalue()):
            st.audio(stego.getvalue(), format="audio/wav")
        epw = st.text_input("Decryption Key", type="password", key="aud_epw")
        if st.button("Extract and Decrypt", key="aud_decode", type="primary",
                     icon=":material/lock_open:", **stretch(st.button)):
            st.session_state.pop("aud_extracted", None)
            try:
                if not stego or not epw:
                    raise ValueError("Select a stego WAV and enter its Key.")
                with st.spinner("Reading audio samples and authenticating payload..."):
                    validate_media_upload(stego, stego.getvalue())
                    with working(["Read", "Extract", "Authenticate", "Decrypt"]):
                        data = run_media_processor(
                            lambda: decode_audio(stego.getvalue(), epw),
                            media_type="audio",
                            operation_type="decode",
                            carrier_format="WAV",
                            carrier_size=len(stego.getvalue()),
                            payload_size=None,
                        )
                st.session_state["aud_extracted"] = data
                record_operation("extracts")
            except Exception as exc:
                st.error(f"Extraction failed. {exc}")
        if st.session_state.get("aud_extracted") is not None:
            download_secret(st.session_state["aud_extracted"], "extracted_secret.bin", "aud_secret_download")


# -----------------------------------------------------------------------------
# Video
# -----------------------------------------------------------------------------
def preview_video(name: str, data: bytes) -> None:
    if name.lower().endswith(".avi"):
        st.info("Web browsers can't play AVI files, so there is no preview. Your file is loaded.")
    else:
        st.video(data)


def render_video_page():
    render_hero("Video Steganography", "Conceal encrypted payloads in video frames and recover them. Output: lossless FFV1 AVI.", "video")
    st.info("MP4 and MOV inputs are converted to FFV1 AVI. Use that AVI for extraction, and do not re-encode or resize it.")
    embed_tab, extract_tab = media_tabs()

    with embed_tab:
        cover_col, settings_col = st.columns([1.05, 1], gap="medium")
        st.session_state.pop("vid_cap_current", None)
        with cover_col, card("vid_carrier"):
            step_header(1, "Choose a cover video", "Drag and drop, or browse your files")
            up = st.file_uploader("Cover video", type=video_input_types, key="vid_cover")
            upload_info(video_input_types)
            raw = up.getvalue() if up else None
            if up and check_selected_media(up, raw):
                preview_video(up.name, raw)
                try:
                    capacity = video_capacity_bytes(raw)
                    st.metric("Estimated payload capacity", format_bytes(capacity))
                    record_capacity("Video", up.name, capacity)
                    st.session_state["vid_cap_current"] = capacity
                except Exception as exc:
                    st.error(f"Cannot inspect video: {exc}")
        with settings_col, card("vid_secret"):
            step_header(2, "Add your secret", "Text or a file, protected with your Key")
            secret, _ = get_secret("vid")
            if up and secret and st.session_state.get("vid_cap_current"):
                capacity_usage(len(secret), st.session_state["vid_cap_current"])
            password = st.text_input("Encryption Key", type="password", key="vid_pw")
            st.caption("Use a strong Key and keep it. You need the same Key to extract.")
            if st.button("Encrypt and Embed", key="vid_encode", type="primary",
                         icon=":material/lock:", **stretch(st.button)):
                if not up or secret is None or not secret or not password:
                    st.error("Select a cover video, provide non-empty payload content, and enter a Key.")
                else:
                    st.session_state.pop("vid_stego_result", None)
                    st.session_state.pop("vid_analysis", None)
                    try:
                        with st.spinner("Encrypting payload and processing video frames. Large videos take a while..."):
                            validate_media_upload(up, raw)
                            started = time.perf_counter()
                            with working(["Validate", "Encrypt", "Embed frames", "Write AVI"]):
                                out = run_media_processor(
                                    lambda: encode_video(raw, secret, password),
                                    media_type="video",
                                    operation_type="encode",
                                    carrier_format="AVI",
                                    carrier_size=len(raw),
                                    payload_size=len(secret),
                                )
                        st.session_state["vid_info"] = {
                            "seconds": time.perf_counter() - started,
                            "carrier": len(raw),
                            "payload": len(secret),
                        }
                        st.session_state["vid_stego_result"] = out
                        st.session_state["vid_cover_bytes"] = (raw, "." + up.name.rsplit(".", 1)[-1].lower())
                        record_operation("embeds", len(secret))
                        st.success("Encrypted payload embedded successfully.")
                    except Exception as exc:
                        st.error(str(exc))

        if st.session_state.get("vid_stego_result"):
            with card("vid_result"):
                step_header(3, "Your stego video", "Download it without editing or converting it")
                result = st.session_state["vid_stego_result"]
                info = st.session_state.get("vid_info")
                if info:
                    for col, (label, value) in zip(st.columns(4), [
                        ("Processing time", f"{info['seconds']:.1f} s"),
                        ("Payload size", format_bytes(info["payload"])),
                        ("Carrier size", format_bytes(info["carrier"])),
                        ("Output size", format_bytes(len(result))),
                    ]):
                        col.metric(label, value)
                st.caption("The lossless AVI can't be previewed in a browser. A desktop player such as VLC can open it.")
                st.download_button(
                    "Download FFV1 AVI", result, "stego_video.avi", "video/x-msvideo",
                    key="vid_download", type="primary", **stretch(st.download_button),
                )
                save_to_private_storage("vid", "stego_video.avi", result)
            if st.session_state.get("vid_cover_bytes"):
                cover, suffix = st.session_state["vid_cover_bytes"]
                render_video_analysis(cover, result, suffix)

    with extract_tab, card("vid_extract"):
        step_header(1, "Recover hidden content", "Upload the stego AVI and enter its Key")
        stego = st.file_uploader("Stego video", type=["avi"], key="vid_extract")
        upload_info(["avi"])
        if stego:
            check_selected_media(stego, stego.getvalue())
        epw = st.text_input("Decryption Key", type="password", key="vid_epw")
        if st.button("Extract and Decrypt", key="vid_decode", type="primary",
                     icon=":material/lock_open:", **stretch(st.button)):
            st.session_state.pop("vid_extracted", None)
            try:
                if not stego or not epw:
                    raise ValueError("Select a stego AVI and enter its Key.")
                with st.spinner("Reading video frames and authenticating payload..."):
                    validate_media_upload(stego, stego.getvalue())
                    with working(["Read frames", "Extract", "Authenticate", "Decrypt"]):
                        data = run_media_processor(
                            lambda: decode_video(stego.getvalue(), epw),
                            media_type="video",
                            operation_type="decode",
                            carrier_format="AVI",
                            carrier_size=len(stego.getvalue()),
                            payload_size=None,
                        )
                st.session_state["vid_extracted"] = data
                record_operation("extracts")
            except Exception as exc:
                st.error(f"Extraction failed. {exc}")
        if st.session_state.get("vid_extracted") is not None:
            download_secret(st.session_state["vid_extracted"], "extracted_secret.bin", "vid_secret_download")


# -----------------------------------------------------------------------------
# Capacity comparison
# -----------------------------------------------------------------------------
def render_capacity_comparison():
    render_hero("Capacity Comparison", "Upload cover media to estimate how many payload bytes each carrier can hold.", "folder")
    carriers = [
        ("Image", "image", "dash_capacity_image", image_input_types,
         lambda data: image_capacity_bytes(Image.open(io.BytesIO(data)))),
        ("Audio", "audio", "dash_capacity_audio", audio_input_types, audio_capacity_bytes),
        ("Video", "video", "dash_capacity_video", video_input_types, video_capacity_bytes),
    ]
    results = {}
    for col, (label, icon_name, key, extensions, capacity_of) in zip(st.columns(3, gap="medium"), carriers):
        with col, card(f"capacity_{icon_name}"):
            render_html(f'<div class="step"><div class="tile">{icon(icon_name)}</div><div class="step-t">{label} carrier</div></div>')
            upload = st.file_uploader(f"{label} file", type=extensions or None, key=key)
            upload_info(extensions)
            if not upload:
                st.caption("Upload a file to see its estimated capacity.")
                continue
            data = upload.getvalue()
            if check_selected_media(upload, data):
                try:
                    results[label] = capacity_of(data)
                    st.metric("Estimated payload capacity", format_bytes(results[label]))
                    record_capacity(label, upload.name, results[label])
                except Exception as exc:
                    st.error(f"Unable to inspect {label.lower()}: {exc}")

    # Drawn only from values calculated above by the backend modules.
    if len(results) >= 2:
        with card("capacity_chart"):
            st.markdown("### Side by side")
            largest = max(results.values()) or 1
            render_html(
                '<div class="bars">' + "".join(
                    f'<div class="bar-row"><b>{label}</b><div class="bar-track">'
                    f'<div class="bar-fill" style="width:{value / largest * 100:.2f}%"></div></div>'
                    f"<span>{format_bytes(value)}</span></div>"
                    for label, value in results.items()
                ) + "</div>"
            )
            capacity_chart(results)
            st.caption("These figures describe the files you uploaded, not every file of that type.")
    else:
        st.caption("A comparison chart appears once at least two carriers have been measured.")

    if st.session_state.get("mv_quality"):
        with card("capacity_quality"):
            st.markdown("### Quality of this session's embeds")
            quality_charts()
            st.caption("PSNR (image) and SNR (audio) are different measures; don't compare one with the other.")


# -----------------------------------------------------------------------------
# Animations (educational only, no real encryption happens here)
# -----------------------------------------------------------------------------
def bit_row(label: str, bits: str, value: str) -> str:
    cells = "".join(f'<div class="bit{" lsb" if i == len(bits) - 1 else ""}">{b}</div>' for i, b in enumerate(bits))
    return f'<div class="bit-row"><span>{label}</span>{cells}<span>{value}</span></div>'


def demo(body: str) -> None:
    render_html(f'<div class="demo"><span class="demo-tag">Demonstration only</span>{body}</div>')


def render_animations_page():
    render_hero("How Steganography Works", "Step through the pipeline from choosing a carrier to recovering the hidden content.", "hide")
    st.info("These animations are educational demonstrations. They do not encrypt, embed or read any of your files.")

    demos = {
        "Encryption": "encrypt",
        "Embedding": "embed",
        "Extraction": "extract",
        "Full security pipeline": "pipeline",
    }
    chosen = st.radio("Choose an animation", list(demos), horizontal=True, key="animation_demo")
    animated_demo(demos[chosen])

    section_title("Stage by stage", "Read through the workflow at your own pace.")
    stages = {
        "1. Carrier": (
            "Carrier media selection",
            "Pick an image, audio clip or video to carry the secret. Larger carriers can usually hold more.",
            '<div class="demo-line">photo.png, recording.wav, clip.mp4</div>',
        ),
        "2. Encrypt": (
            "AES-256-GCM encryption",
            "The message or file is encrypted with a key derived from your Key. GCM also adds an authentication tag.",
            '<div class="demo-line">Plain text: MEET AT NOON</div>'
            '<div class="demo-line">Example ciphertext (made up): 9f 3a c1 07 5e b2 …  + authentication tag</div>',
        ),
        "3. To binary": (
            "Payload-to-binary conversion",
            "The encrypted bytes are written as a stream of 0s and 1s. The text below is only there to show the idea.",
            '<div class="demo-line">"Hi" → 01001000 01101001</div>',
        ),
        "4. Embed": (
            "LSB embedding",
            "The least significant (last) bit of a carrier value is replaced with a payload bit.",
            bit_row("Before", "11001000", "200") + bit_row("After", "11001001", "201"),
        ),
        "5. Stego file": (
            "Stego-media generation",
            "The changed values are saved in a lossless format: PNG, PCM WAV or FFV1 AVI.",
            '<div class="demo-line">carrier + encrypted bits → stego file</div>',
        ),
        "6. Extract": (
            "Payload extraction",
            "The hidden bits are read back from the stego file and regrouped into bytes.",
            '<div class="demo-line">…1, 0, 1, 1, 0, 0 … → encrypted bytes</div>',
        ),
        "7. Decrypt": (
            "Authentication and decryption",
            "GCM checks the authentication tag. A wrong Key or altered data fails the check and nothing is released.",
            '<div class="demo-line">Correct Key and intact data → original content</div>'
            '<div class="demo-line">Wrong Key or altered data → rejected</div>',
        ),
    }
    selected = st.radio("Select a workflow stage", list(stages), horizontal=True, key="animation_stage")
    index = list(stages).index(selected)
    short_names = ["Carrier", "Encrypt", "To binary", "Embed", "Stego file", "Extract", "Decrypt"]
    render_html(
        '<div class="track">' + "".join(
            f'<div class="node{" on" if i == index else ""}"><b>{i + 1}</b>{name}</div>'
            for i, name in enumerate(short_names)
        ) + "</div>"
    )
    title, text, body = stages[selected]
    with card("stage"):
        st.markdown(f"### {title}")
        st.write(text)
        demo(body)
        st.progress((index + 1) / len(stages))

    section_title("How each carrier hides data", "Simplified views with example values.")
    image_tab, audio_tab, video_tab = st.tabs(["Image LSB", "Audio LSB", "Video frames"])
    with image_tab, card("demo_image"):
        st.write("Each pixel has colour values. Their last bits hold payload bits.")
        demo(
            bit_row("Red", "11001001", "201") + bit_row("Green", "01111000", "120") + bit_row("Blue", "00111001", "57")
            + '<div class="bits-caption">Before embedding: 200, 121, 57. A value that already ends in the right bit does not change.</div>'
        )
    with audio_tab, card("demo_audio"):
        st.write("Sound is stored as a long list of samples. The last bit of each sample can hold a payload bit.")
        bars = "".join(
            f'<i style="height:{height}%;animation-delay:{i * 0.07:.2f}s"></i>'
            for i, height in enumerate([30, 52, 74, 46, 90, 62, 38, 80, 100, 68, 44, 58, 86, 50, 34, 72, 94, 56, 40, 64])
        )
        demo(
            f'<div class="wave">{bars}</div>'
            '<div class="demo-line">Sample 12004: 0010111011100100</div>'
            '<div class="demo-line">Sample 12005: 0010111011100101  (last bit now carries a 1)</div>'
        )
    with video_tab, card("demo_video"):
        st.write("A video is a sequence of frames. Payload data is stored in the pixel values of those frames.")
        frames = ""
        for frame in range(4):
            pixels = "".join(
                f'<i class="p" style="animation-delay:{frame + (p // 5) * 0.2:.1f}s"></i>' if p % 3 == 0 else "<i></i>"
                for p in range(20)
            )
            frames += f'<div><div class="frame"><div class="pixels">{pixels}</div></div><div class="frame-label">Frame {frame + 1}</div></div>'
        demo(f'<div class="frames">{frames}</div><div class="bits-caption">The real pixel order is set by the video module.</div>')

    st.warning("Use the generated lossless output for extraction. Recompression, resizing or lossy conversion can damage embedded data.")


# -----------------------------------------------------------------------------
# About, history, stored files, admin
# -----------------------------------------------------------------------------
def render_about_page():
    render_hero("About MediaVault", "A Key-protected multimedia data-hiding application built with Python and Streamlit.")
    formats_col, process_col = st.columns(2, gap="medium")
    with formats_col, card("about_formats"):
        st.markdown("### Supported formats")
        st.markdown(
            "- **Image:** PNG, BMP, or JPG/JPEG input; PNG output.\n"
            f"- **Audio:** {', '.join(ext.upper() for ext in audio_input_types) or 'No detected input formats'} input; PCM WAV output.\n"
            "- **Video:** AVI, MP4, or MOV input; FFV1 AVI output."
        )
    with process_col, card("about_security"):
        st.markdown("### Security and processing")
        st.markdown(
            "- Payloads are encrypted with AES-256-GCM using a Key-derived key.\n"
            "- The same Key is required to authenticate and decrypt extracted content.\n"
            "- Image payload bits are stored in pixel colour-channel LSBs.\n"
            "- Audio payload bits are stored in decoded PCM sample LSBs.\n"
            "- Video payload bits are stored in frame pixel colour values."
        )
    st.warning(
        "Avoid lossy conversion, resizing, recompression, or re-encoding after embedding. "
        "Such changes may alter embedded bits and prevent successful extraction."
    )


def render_history_page():
    if current_user is None:
        st.error("Login is required to view processing history.")
        st.stop()
    render_hero("Processing History", "Your operation history.", "file")
    history = HistoryRepository(db_session)
    rows = history.for_user(current_user.id, current_user.id, current_user.role)
    if not rows:
        st.info("No processing history yet. Your next embed or extract will appear here.")
        return
    successes = sum(1 for row in rows if row.success)
    total_col, ok_col, failed_col = st.columns(3)
    total_col.metric("Operations", len(rows))
    ok_col.metric("Successful", successes)
    failed_col.metric("Failed", len(rows) - successes)
    st.dataframe([
        {
            "Media": row.media_type,
            "Operation": row.operation_type,
            "Algorithm": row.algorithm,
            "Status": "Success" if row.success else "Failure",
            "Timestamp": row.timestamp,
            "Metadata": row.input_metadata,
        }
        for row in rows
    ], **stretch(st.dataframe))


def render_stored_files_page():
    if current_user is None:
        st.error("Login is required to view stored files.")
        st.stop()
    render_hero("My Stored Files", "Private objects owned by your account.", "folder")
    repository = StoredFileRepository(db_session)
    manager = FileManager(R2Client(), repository)
    rows = repository.for_owner(current_user.id)
    if not rows:
        st.info("No stored files yet. After embedding, choose Save to private storage.")
    for row in rows:
        with card(f"file_{row.id}"):
            details = f"{row.media_category} · {row.mime_type} · {row.file_size:,} bytes · {row.created_at}"
            render_html(
                f'<div class="file-chip">{icon("file")}<div><div class="file-name">{html.escape(str(row.original_filename))}</div>'
                f'<div class="file-meta">{html.escape(details)}</div></div></div>'
            )
            col1, col2, col3 = st.columns(3)
            with col1:
                if st.button("Download", key=f"download_{row.id}", **stretch(st.button)):
                    try:
                        if os.getenv("R2_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
                            st.download_button(
                                "Download local file",
                                data=manager.download(current_user.id, row.id),
                                file_name=row.original_filename,
                                mime=row.mime_type,
                                key=f"download_local_{row.id}",
                            )
                        else:
                            url = manager.presigned_url(current_user.id, row.id)
                            st.link_button("Open short-lived download", url)
                    except (StorageAccessDenied, Exception):
                        st.error("Download authorization failed.")
            with col2:
                if st.button("Delete", key=f"delete_{row.id}", type="secondary", **stretch(st.button)):
                    st.session_state[f"confirm_delete_{row.id}"] = True
            with col3:
                if st.session_state.get(f"confirm_delete_{row.id}") and st.button(
                    "Confirm delete", key=f"confirm_{row.id}", type="primary", **stretch(st.button)
                ):
                    try:
                        manager.delete(current_user.id, row.id)
                        st.session_state.pop(f"confirm_delete_{row.id}", None)
                        st.success("Stored file deleted.")
                        st.rerun()
                    except (StorageAccessDenied, Exception):
                        st.error("Delete authorization failed.")


def render_admin_page():
    if current_user is None or current_user.role != "admin":
        st.error("Administrator access is required.")
        st.stop()
    render_hero("Admin Dashboard", "System-wide authorized history.")
    try:
        rows = HistoryRepository(db_session).for_admin(current_user.role)
        st.dataframe([
            {
                "User": row.user_id,
                "Media": row.media_type,
                "Operation": row.operation_type,
                "Algorithm": row.algorithm,
                "Status": "Success" if row.success else "Failure",
                "Timestamp": row.timestamp,
            }
            for row in rows
        ], **stretch(st.dataframe))
    except PermissionError:
        st.error("Admin access denied.")


# -----------------------------------------------------------------------------
# Authentication and persistent application bootstrap
# -----------------------------------------------------------------------------
def apply_streamlit_secrets() -> None:
    try:
        secrets = st.secrets
    except Exception:
        return
    for key in (
        "APP_ENV", "APP_SECRET_KEY", "DATABASE_URL", "RESEND_API_KEY", "RESEND_FROM_EMAIL", "ADMIN_EMAILS",
        "R2_ENABLED", "R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME",
        "R2_REGION", "R2_PRESIGN_EXPIRY_SECONDS", "R2_PRESIGN_MAX_EXPIRY_SECONDS", "RESEND_ENABLED",
        "UPLOAD_LIMIT_BYTES", "AUDIT_LOG_LEVEL", "PROCESSING_TIMEOUT_SECONDS",
        "PROCESSING_CONCURRENT_LIMIT", "RATE_LIMIT_HASH_KEY",
    ):
        if key in os.environ:
            continue
        try:
            value = secrets.get(key)
        except Exception:
            continue
        if value is not None:
            os.environ[key] = str(value)


apply_streamlit_secrets()

try:
    validate_environment()
except ConfigurationError as exc:
    st.error(str(exc))
    st.stop()

if "db_session" not in st.session_state:
    try:
        session_factory = configure_database()
        ensure_local_sqlite_schema(session_factory)
        st.session_state["db_session"] = session_factory()
    except Exception as exc:
        st.error("Database configuration is unavailable. Check DATABASE_URL and migrations.")
        st.stop()

db_session = st.session_state["db_session"]
auth = build_sqlalchemy_auth(db_session)

current_user = None
session_id = st.session_state.get("auth_session_id")
if session_id:
    current_user = auth.restore_session(session_id)
    if current_user is None:
        st.session_state.pop("auth_session_id", None)
        st.error("Your session is no longer valid.")

# -----------------------------------------------------------------------------
# Sidebar navigation
# -----------------------------------------------------------------------------
with st.sidebar:
    render_html(
        '<div class="brand">'
        '<div class="brand-name">MediaVault</div><div class="brand-sub">Multimedia Steganography</div></div>'
    )
    nav_options = ["Dashboard", "Image", "Audio", "Video", "Capacity", "Animations", "Research", "About"]
    if current_user:
        nav_options += ["History", "My Stored Files"]
        if current_user.role == "admin":
            nav_options.append("Admin")
    # After logout or session expiry a protected page may still be selected.
    if st.session_state.get("main_navigation", "Dashboard") not in nav_options:
        st.session_state["main_navigation"] = "Dashboard"
    page = st.radio(
        "Navigation",
        nav_options,
        format_func=NAV_LABELS.get,
        label_visibility="collapsed",
        key="main_navigation",
        on_change=reset_media_tab,
    )
    render_html(
        '<div class="secure-box"><div class="secure-title"><span class="dot"></span>AES-256-GCM enabled</div>'
        '<div class="secure-text">Content is encrypted before it is hidden. Keep your Key safe: you need it to extract. '
        "Lossless outputs help preserve embedded data.</div></div>"
    )
    if current_user:
        render_html('<div class="secure-title"><span class="dot"></span>Signed in</div>')
        if st.button("Logout", key="sidebar_logout", icon=":material/logout:", **stretch(st.button)):
            clear_session_visuals()
            logout(auth)
    else:
        render_html('<div class="secure-title"><span class="dot off"></span>Guest mode: not signed in</div>')
        st.button(
            "Login or Register", key="sidebar_login", icon=":material/login:",
            on_click=open_auth, args=("login",), **stretch(st.button),
        )
    st.caption("M.Tech project")

# -----------------------------------------------------------------------------
# Page router
# -----------------------------------------------------------------------------
if current_user is not None:
    close_auth()

install_enhancements()
page_slug = page.replace(" ", "_")
# A different animation name per page makes the entrance replay on every page change.
render_html(
    f"<style>.st-key-page_{page_slug} {{ animation: enter_{page_slug} .35s ease backwards; }}"
    f"@keyframes enter_{page_slug} {{ from {{ opacity: 0; }} }}"
    ".st-key-mv_enhancer { position: absolute; height: 0; overflow: hidden; }</style>"
)
with st.container(key=f"page_{page_slug}"):
    if page == "Dashboard":
        render_dashboard(auth)
    elif page == "Image":
        render_image_page()
    elif page == "Audio":
        render_audio_page()
    elif page == "Video":
        render_video_page()
    elif page == "Capacity":
        render_capacity_comparison()
    elif page == "Animations":
        render_animations_page()
    elif page == "History":
        render_history_page()
    elif page == "My Stored Files":
        render_stored_files_page()
    elif page == "Admin":
        render_admin_page()
    elif page == "Research":
        render_research_page()
    else:
        render_about_page()