from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import os

from model_loader import get_tts_singleton

AUDIO_DIR = os.environ.get("AUDIO_DIR", os.path.join(os.path.dirname(__file__), "generated_audio"))
BASE_URL = os.environ.get("PUBLIC_TTS_BASE_URL", "http://localhost:8000")

app = FastAPI(title="Python TTS Service", version="1.0.0")

# CORS: allow Node API (and/or your React app if hitting Python directly in dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5000,http://localhost:3000").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class SynthesizeRequest(BaseModel):
    text: str

@app.on_event("startup")
def startup():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    # Load model once, keep in memory
    get_tts_singleton()

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/synthesize")
def synthesize(req: SynthesizeRequest):
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text must be a non-empty string")
    if len(text) > 5000:
        raise HTTPException(status_code=413, detail="text too long")

    tts = get_tts_singleton()
    result = tts.synthesize(
        text=text,
        audio_dir=AUDIO_DIR,
        base_url=BASE_URL
    )
    return result

@app.get("/audio/{filename}")
def get_audio(filename: str):
    # basic hardening: prevent path traversal
    if "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="invalid filename")
    path = os.path.join(AUDIO_DIR, filename)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(path, media_type="audio/wav", filename=filename)
