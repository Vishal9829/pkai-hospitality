# Stage 1: Export arnabdhar/YOLOv8-nano-aadhar-card to lightweight ONNX
FROM python:3.11-slim AS exporter
WORKDIR /export
RUN pip install --no-cache-dir huggingface_hub ultralytics onnx onnxslim
RUN python -c "\
from huggingface_hub import hf_hub_download; \
from ultralytics import YOLO; \
pt = hf_hub_download('arnabdhar/YOLOv8-nano-aadhar-card', 'model.pt'); \
YOLO(pt).export(format='onnx', imgsz=640, simplify=True); \
import shutil, os; \
onnx_path = pt.replace('.pt', '.onnx'); \
shutil.copy(onnx_path, '/export/yolov8n_aadhaar.onnx')"

# Stage 2: Minimal CPU runtime (no PyTorch, <300MB RAM)
FROM python:3.11-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 libgl1 libglib2.0-0 && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --from=exporter /export/yolov8n_aadhaar.onnx /app/yolov8n_aadhaar.onnx
COPY main.py .

EXPOSE 10000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "10000"]
