"""CSV and PDF report generation from safe experiment metadata."""

from __future__ import annotations

import csv
import io

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


SAFE_FIELDS = (
    "experiment_id", "timestamp", "carrier_type", "algorithm", "payload_size",
    "capacity", "capacity_utilization_percent", "embedding_seconds",
    "extraction_seconds", "extraction_verified", "quality_psnr", "quality_ssim", "observations",
)


def experiment_csv(results: list[dict]) -> bytes:
    output = io.StringIO()
    fields = [field for field in SAFE_FIELDS if any(field in row for row in results)]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(results)
    return output.getvalue().encode("utf-8")


def experiment_pdf(results: list[dict]) -> bytes:
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=letter)
    y = 750
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(50, y, "Multimedia Steganography Research Report")
    y -= 30
    pdf.setFont("Helvetica", 9)
    for index, result in enumerate(results, start=1):
        for key in SAFE_FIELDS:
            if key in result:
                pdf.drawString(50, y, f"{key}: {result[key]}")
                y -= 12
                if y < 40:
                    pdf.showPage()
                    y = 750
        y -= 10
    pdf.save()
    return output.getvalue()
