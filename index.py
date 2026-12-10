import io
import json
import os
from typing import List, Literal, Optional

import fitz  # PyMuPDF
import pytesseract
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel, Field
import streamlit as st

load_dotenv()

DISCLAIMER = (
    "Disclaimer: MediClarify is for educational and appointment-preparation purposes only. "
    "It does not diagnose conditions, interpret clinical risk definitively, or replace a qualified doctor."
)


class MetricItem(BaseModel):
    term: str
    value: str
    reference_range: Optional[str] = None
    status: Literal["Normal", "Borderline", "Out of Range", "Unclear"]
    plain_explanation: str


class ClarifyResult(BaseModel):
    overview: str
    metrics: List[MetricItem] = Field(default_factory=list)
    doctor_questions: List[str] = Field(default_factory=list)
    disclaimer: str = DISCLAIMER


def extract_text(uploaded_file, pasted_text: str) -> str:
    if pasted_text.strip():
        return pasted_text.strip()
    if uploaded_file is None:
        return ""

    data = uploaded_file.getvalue()
    name = uploaded_file.name.lower()

    if name.endswith(".pdf"):
        doc = fitz.open(stream=data, filetype="pdf")
        text = "\n".join(page.get_text("text") for page in doc).strip()
        if text:
            return text
        ocr_pages = []
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            ocr_pages.append(pytesseract.image_to_string(img))
        return "\n".join(ocr_pages).strip()

    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        img = Image.open(io.BytesIO(data))
        return pytesseract.image_to_string(img).strip()

    if name.endswith(".txt"):
        return data.decode("utf-8", errors="replace").strip()

    return ""


def analyze_report(report_text: str, api_key: str) -> ClarifyResult:
    client = genai.Client(api_key=api_key)
    prompt = f"""
Explain this medical/lab report in simple, calm language for a patient.
- Do NOT diagnose diseases or prescribe treatments.
- Break down key abbreviations, units, values, and reference ranges.
- Provide 4-6 practical questions the patient can ask their doctor.

Report:
\"\"\"
{report_text}
\"\"\"
"""
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ClarifyResult,
            temperature=0.2,
        ),
    )
    parsed = json.loads(response.text)
    parsed["disclaimer"] = DISCLAIMER
    return ClarifyResult(**parsed)


st.set_page_config(page_title="MediClarify", page_icon="🩺", layout="centered")
st.title("🩺 MediClarify")
st.caption("Turn complex medical report jargon and reference ranges into clear notes and doctor questions.")
st.info(DISCLAIMER)

api_key = os.getenv("GEMINI_API_KEY") or st.text_input("Gemini API Key", type="password")
uploaded = st.file_uploader("Upload report (PDF, PNG, JPG, TXT)", type=["pdf", "png", "jpg", "jpeg", "webp", "txt"])
pasted = st.text_area("Or paste report text here", height=140, placeholder="e.g., Hemoglobin: 11.4 g/dL (Ref: 13.0 - 17.0)...")

if st.button("Clarify Report", type="primary"):
    if not api_key:
        st.error("Please enter or set GEMINI_API_KEY.")
        st.stop()

    report_text = extract_text(uploaded, pasted)
    if not report_text:
        st.warning("Please upload a readable report file or paste report text.")
        st.stop()

    with st.spinner("Simplifying report details..."):
        result = analyze_report(report_text, api_key)

    st.subheader("Overview")
    st.write(result.overview)

    st.subheader("Key Terms & Values")
    for m in result.metrics:
        ref = f" | Ref: {m.reference_range}" if m.reference_range else ""
        st.markdown(f"**{m.term}** — `{m.value}`{ref} (**{m.status}**)")
        st.write(m.plain_explanation)

    st.subheader("Questions for Your Doctor")
    for q in result.doctor_questions:
        st.markdown(f"- {q}")
