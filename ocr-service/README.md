# PKAI ID Extractor Service (Render Free Tier)

1. Push this `/ocr-service` directory (or the whole repo with Root Directory = `ocr-service`) to GitHub (`Vishal9829/...`).
2. In Render (`https://dashboard.render.com/project/prj-dbhff6psrm7s73fn5ci0`), create a **Web Service** using **Docker** runtime pointing to `ocr-service`.
3. Copy the resulting `https://<service>.onrender.com` URL and set it in `checkin.html` / `/api/.env`.
