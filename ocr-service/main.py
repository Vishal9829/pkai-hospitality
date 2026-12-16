import io
import os
import re
import tempfile
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, ImageOps
import zxingcpp
from rapidocr_onnxruntime import RapidOCR

app = FastAPI(title="PKAI ID Extractor (Mirage + RapidOCR + ZXing)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://pkai.in", "https://www.pkai.in", "http://localhost:3000"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

ocr_engine = RapidOCR()
mirage_model = None
try:
    import cactus
    mirage_model = cactus.Mirage()
except Exception:
    mirage_model = None


def _extract_fields(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    id_number = ""
    name = ""
    for ln in lines:
        if re.search(r"\bvid\b", ln, re.I):
            continue
        m12 = re.search(r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)", ln)
        if m12:
            id_number = re.sub(r"\D", "", m12.group(1))
            break

    for i, ln in enumerate(lines):
        if re.search(r"(?:DOB|Date of Birth|Year of Birth|YOB)", ln, re.I) and i > 0:
            cand = re.sub(r"[^A-Za-z\s.]", "", lines[i - 1]).strip()
            if len(cand) >= 3:
                name = cand
                break
    return {"id_number": id_number, "name": name}


@app.get("/health")
def health():
    return {"status": "ok", "mirage_loaded": mirage_model is not None}


@app.post("/extract-id")
async def extract_id(file: UploadFile = File(...)):
    raw = await file.read()
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")

    # 1. Fast C++ ZXing QR check
    qr_hits = zxingcpp.read_barcodes(img)
    if qr_hits:
        return {"qr_text": qr_hits[0].text, "source": "zxingcpp"}

    # 2. RapidOCR (ultra-fast deterministic OCR on 512MB RAM)
    result, _ = ocr_engine(img)
    ocr_text = "\n".join([item[1] for item in (result or [])])
    fields = _extract_fields(ocr_text)
    if fields["id_number"] or fields["name"]:
        return {**fields, "source": "rapidocr"}

    # 3. Fallback to Cactus Mirage vision model if loaded
    if mirage_model is not None:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=True) as tmp:
            img.save(tmp.name, format="JPEG", quality=90)
            desc = mirage_model.describe(tmp.name)
            m_fields = _extract_fields(str(desc))
            return {**m_fields, "raw": str(desc), "source": "cactus-mirage"}

    return {"id_number": "", "name": "", "source": "none"}
