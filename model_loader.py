import os
from tts_engine import TTSEngine

_tts_singleton = None

def get_tts_singleton() -> TTSEngine:
    global _tts_singleton
    if _tts_singleton is None:
        base = os.path.dirname(__file__)
        _tts_singleton = TTSEngine(
            model_name=os.environ.get("TTS_MODEL_NAME", "khmer_base_fe"),
            config_path=os.environ.get("TTS_CONFIG_PATH", os.path.join(base, "config.yaml")),
            vocab_path=os.environ.get("TTS_VOCAB_PATH", os.path.join(base, "vocab.txt")),
            checkpoint_path=os.environ.get("TTS_CHECKPOINT_PATH", os.path.join(base, "checkpoints", "G_207000.pth")),
            device=os.environ.get("TTS_DEVICE", "cuda"),
        )
        _tts_singleton.load()
    return _tts_singleton