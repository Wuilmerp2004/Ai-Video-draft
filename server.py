import os
import uuid
from pathlib import Path
from typing import Dict, Any

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from realitydefender import RealityDefender

API_KEY = os.getenv("smoothly-coding-portal")
if not API_KEY:
    raise RuntimeError("Missing REALITY_DEFENDER_API_KEY environment variable")

app = FastAPI(title="Reality Defender Web Demo")

# Allow local dev frontends (adjust in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5500", "http://127.0.0.1:5500"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Limits from your table
MAX_BYTES = {
    "video": 262_144_000,  # 250 MB
    "image": 52_428_800,   # 50 MB
    "audio": 20_971_520,   # 20 MB
    "text": 5_242_880,     # 5 MB
}

EXT_MAP = {
    "video": {".mp4", ".mov"},
    "image": {".jpg", ".jpeg", ".png", ".gif", ".webp"},
    "audio": {".flac", ".wav", ".mp3", ".m4a", ".aac", ".alac", ".ogg"},
    "text": {".txt"},
}

UPLOAD_DIR = Path("./uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

def classify_ext(ext: str) -> str | None:
    ext = ext.lower()
    for kind, exts in EXT_MAP.items():
        if ext in exts:
            return kind
    return None

async def save_upload_to_disk(file: UploadFile) -> Path:
    ext = Path(file.filename or "").suffix.lower()
    kind = classify_ext(ext)
    if not kind:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    # Stream to disk and enforce size limit
    limit = MAX_BYTES[kind]
    out_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"

    total = 0
    with out_path.open("wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)  # 1MB chunks
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                out_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"File too large for {kind}. Limit is {limit} bytes.")
            f.write(chunk)

    return out_path

@app.post("/analyze")
async def analyze(file: UploadFile = File(...)) -> Dict[str, Any]:
    """
    Upload file to server -> server uploads to Reality Defender -> returns request_id.
    """
    path = await save_upload_to_disk(file)

    rd = RealityDefender(api_key=API_KEY)

    try:
        response = await rd.upload(file_path=str(path))
        # response: {"request_id": str, "media_id": str}
        return response
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
    finally:
        # Optional: keep file if you want audit trail
        path.unlink(missing_ok=True)

@app.get("/result/{request_id}")
async def result(request_id: str) -> Dict[str, Any]:
    """
    Poll for result until complete (SDK handles polling).
    Returns: {"status":..., "score":..., "models":[...]}
    """
    rd = RealityDefender(api_key=API_KEY)
    try:
        res = await rd.get_result(request_id)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Get result failed: {str(e)}")