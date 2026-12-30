"""Streamlit research and evaluation page."""

from __future__ import annotations

import streamlit as st

from backend.modules.image_stego import encode_image, decode_image, image_psnr
from backend.security.file_validation import validate_upload
from backend.research.dct_stego import dct_capacity, decode_dct, encode_dct
from backend.research.image_metrics import psnr, ssim
from backend.research.steganalysis import analyze_image
from backend.research.report_generator import experiment_csv, experiment_pdf
from backend.research.experiment_runner import run_dct_experiment


def render_research_page() -> None:
    st.markdown("# Research & Evaluation")
    tabs = st.tabs(["LSB vs DCT", "Steganalysis", "Reports"])

    with tabs[0]:
        upload = st.file_uploader("Original PNG", type=["png"], key="research_image")
        payload = st.text_input("Experimental payload", key="research_payload")
        password = st.text_input("LSB Key (DCT remains raw-payload experimental)", type="password")
        if upload and payload and st.button("Run image experiment"):
            cover = upload.getvalue()
            try:
                validate_upload(upload.name, cover, getattr(upload, "type", None))
                lsb = encode_image(cover, payload.encode(), password) if password else None
                dct = encode_dct(cover, payload.encode())
                extracted = decode_dct(dct)
                st.session_state["research_report_result"] = run_dct_experiment(cover, payload.encode())
                st.session_state["research_report_result"]["quality_psnr"] = psnr(cover, dct)
                st.session_state["research_report_result"]["quality_ssim"] = ssim(cover, dct)
                col1, col2 = st.columns(2)
                with col1:
                    st.image(cover, caption="Original")
                with col2:
                    st.image(dct, caption="DCT experimental")
                st.write({
                    "DCT usable capacity bytes": dct_capacity(cover),
                    "DCT payload": len(payload.encode()),
                    "DCT extraction verified": extracted == payload.encode(),
                    "DCT PSNR": psnr(cover, dct),
                    "DCT SSIM": ssim(cover, dct),
                })
                if lsb:
                    st.image(lsb, caption="Production LSB")
                    st.write({
                        "LSB PSNR": psnr(cover, lsb),
                        "LSB SSIM": ssim(cover, lsb),
                        "LSB extraction verified": decode_image(lsb, password) == payload.encode(),
                    })
            except Exception as exc:
                st.error(str(exc))

    with tabs[1]:
        image = st.file_uploader("Image for statistical analysis", type=["png", "jpg", "jpeg"], key="analysis_image")
        if image and st.button("Run steganalysis"):
            try:
                validate_upload(image.name, image.getvalue(), getattr(image, "type", None))
                st.json(analyze_image(image.getvalue()))
                st.caption("Statistical anomaly only; not proof of steganography.")
            except Exception as exc:
                st.error(str(exc))

    with tabs[2]:
        st.caption("Safe experiment metadata only; payload contents and Keys are excluded.")
        result = st.session_state.get("research_report_result")
        if not result:
            st.info("Run an experiment to add metadata for report export.")
        else:
            rows = [result]
            st.download_button("Download CSV", experiment_csv(rows), "research.csv", "text/csv")
            st.download_button("Download PDF", experiment_pdf(rows), "research.pdf", "application/pdf")
