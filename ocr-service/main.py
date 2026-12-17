import io
import os
import re
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

app = FastAPI(title="PKAI Aadhaar OCR (YOLOv8n ONNX + RapidOCR)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://pkai.in", "https://www.pkai.in", "http://localhost:3000", "*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

CLASSES = {0: "AADHAR_NUMBER", 1: "DATE_OF_BIRTH", 2: "GENDER", 3: "NAME", 4: "ADDRESS"}
MODEL_PATH = os.environ.get("YOLO_ONNX_PATH", "/app/yolov8n_aadhaar.onnx")

yolo_sess = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"]) if os.path.exists(MODEL_PATH) else None
ocr_engine = RapidOCR()

VERHOEFF_D = [
    [0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
    [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0],
]
VERHOEFF_P = [
    [0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
    [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8],
]


def verhoeff_valid(num: str) -> bool:
    if not re.fullmatch(r"[2-9]\d{11}", num):
        return False
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = VERHOEFF_D[c][VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def _letterbox(img: Image.Image, size: int = 640):
    w, h = img.size
    scale = min(size / w, size / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = img.resize((nw, nh), Image.BILINEAR)
    canvas = Image.new("RGB", (size, size), (114, 114, 114))
    pad_x, pad_y = (size - nw) // 2, (size - nh) // 2
    canvas.paste(resized, (pad_x, pad_y))
    arr = np.asarray(canvas, dtype=np.float32) / 255.0
    arr = np.transpose(arr, (2, 0, 1))[None, ...]
    return arr, scale, pad_x, pad_y


def _nms(boxes, scores, iou_thresh=0.45):
    if not boxes:
        return []
    b = np.array(boxes, dtype=np.float32)
    s = np.array(scores, dtype=np.float32)
    order = s.argsort()[::-1]
    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        if order.size == 1:
            break
        xx1 = np.maximum(b[i, 0], b[order[1:], 0])
        yy1 = np.maximum(b[i, 1], b[order[1:], 1])
        xx2 = np.minimum(b[i, 2], b[order[1:], 2])
        yy2 = np.minimum(b[i, 3], b[order[1:], 3])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        area_i = (b[i, 2] - b[i, 0]) * (b[i, 3] - b[i, 1])
        area_o = (b[order[1:], 2] - b[order[1:], 0]) * (b[order[1:], 3] - b[order[1:], 1])
        iou = inter / (area_i + area_o - inter + 1e-6)
        order = order[1:][iou <= iou_thresh]
    return keep


def detect_aadhaar_fields(img: Image.Image, conf_thresh: float = 0.25) -> dict:
    if yolo_sess is None:
        return {}
    inp_name = yolo_sess.get_inputs()[0].name
    blob, scale, pad_x, pad_y = _letterbox(img, 640)
    preds = yolo_sess.run(None, {inp_name: blob})[0]  # (1, 9, 8400) -> 4 box + 5 classes
    preds = np.squeeze(preds, 0).T  # (8400, 9)

    boxes_by_cls = {}
    w, h = img.size
    for row in preds:
        cls_scores = row[4:]
        cls_id = int(np.argmax(cls_scores))
        conf = float(cls_scores[cls_id])
        if conf < conf_thresh:
            continue
        cx, cy, bw, bh = row[:4]
        x1 = max(0, int((cx - bw / 2 - pad_x) / scale) - 6)
        y1 = max(0, int((cy - bh / 2 - pad_y) / scale) - 6)
        x2 = min(w, int((cx + bw / 2 - pad_x) / scale) + 6)
        y2 = min(h, int((cy + bh / 2 - pad_y) / scale) + 6)
        if x2 <= x1 or y2 <= y1:
            continue
        boxes_by_cls.setdefault(cls_id, {"boxes": [], "scores": []})
        boxes_by_cls[cls_id]["boxes"].append([x1, y1, x2, y2])
        boxes_by_cls[cls_id]["scores"].append(conf)

    detected = {}
    for cls_id, item in boxes_by_cls.items():
        keep = _nms(item["boxes"], item["scores"])
        if keep:
            best_idx = keep[0]
            detected[CLASSES[cls_id]] = item["boxes"][best_idx]
    return detected


def _ocr_crop(crop: Image.Image) -> str:
    if crop.height < 48:
        scale = 48 / max(1, crop.height)
        crop = crop.resize((int(crop.width * scale), 48), Image.BICUBIC)
    res, _ = ocr_engine(np.asarray(crop))
    return " ".join([item[1].strip() for item in (res or []) if item[1].strip()])


@app.get("/health")
def health():
    return {"status": "ok", "yolo_loaded": yolo_sess is not None}


@app.post("/extract-id")
async def extract_id(file: UploadFile = File(...)):
    raw = await file.read()
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")

    fields = {"id_number": "", "name": "", "dob": "", "gender": "", "address": "", "source": "rapidocr"}
    boxes = detect_aadhaar_fields(img)
    if boxes:
        fields["source"] = "yolov8-aadhaar+rapidocr"
        if "AADHAR_NUMBER" in boxes:
            txt = _ocr_crop(img.crop(boxes["AADHAR_NUMBER"]))
            digits = re.sub(r"\D", "", txt)
            m = re.search(r"([2-9]\d{11})", digits)
            if m and verhoeff_valid(m.group(1)):
                fields["id_number"] = m.group(1)
            elif m:
                fields["id_number"] = m.group(1)
        if "NAME" in boxes:
            txt = _ocr_crop(img.crop(boxes["NAME"]))
            fields["name"] = re.sub(r"[^A-Za-z\s.]", "", txt).strip()
        if "DATE_OF_BIRTH" in boxes:
            txt = _ocr_crop(img.crop(boxes["DATE_OF_BIRTH"]))
            m = re.search(r"(\d{2}/\d{2}/\d{4}|\d{4})", txt)
            if m:
                fields["dob"] = m.group(1)
        if "GENDER" in boxes:
            txt = _ocr_crop(img.crop(boxes["GENDER"])).lower()
            if "female" in txt:
                fields["gender"] = "Female"
            elif "male" in txt:
                fields["gender"] = "Male"
        if "ADDRESS" in boxes:
            txt = _ocr_crop(img.crop(boxes["ADDRESS"]))
            fields["address"] = re.sub(r"^address\s*:?\s*", "", txt, flags=re.I).strip()
        return fields

    # Fallback: full-image RapidOCR if YOLO found no boxes
    res, _ = ocr_engine(np.asarray(img))
    lines = [item[1].strip() for item in (res or []) if item[1].strip()]
    for ln in lines:
        if re.search(r"\bvid\b", ln, re.I):
            continue
        m12 = re.search(r"(?<!\d)([2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4})(?!\d)", ln)
        if m12:
            d = re.sub(r"\D", "", m12.group(1))
            if verhoeff_valid(d):
                fields["id_number"] = d
                break
    for i, ln in enumerate(lines):
        m_dob = re.search(r"(\d{2}/\d{2}/\d{4})", ln)
        if (m_dob or re.search(r"(?:DOB|Date of Birth|Year of Birth|YOB)", ln, re.I)) and i > 0:
            if m_dob:
                fields["dob"] = m_dob.group(1)
            cand = re.sub(r"[^A-Za-z\s.]", "", lines[i - 1]).strip()
            if len(cand) >= 3:
                fields["name"] = cand
            break
    return fields
