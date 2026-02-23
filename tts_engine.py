import os
import re
import uuid
import time
from dataclasses import dataclass

import numpy as np
import soundfile as sf
import torch

from utils.task import load_checkpoint, load_vocab
from utils.hparams import get_hparams_from_file
from model.models import SynthesizerTrn
from text import tokenizer


@dataclass
class EngineMeta:
    sample_rate: int
    device: str
    model_name: str


class TTSEngine:
    def __init__(self, model_name: str, config_path: str, checkpoint_path: str, vocab_path: str, device: str = "cuda"):
        self.model_name = model_name
        self.config_path = config_path
        self.checkpoint_path = checkpoint_path
        self.vocab_path = vocab_path
        self.device = device

        self.hps = None
        self.symbols = None
        self.net_g = None
        self.meta = None

        # Match your notebook defaults
        self.noise_scale = float(os.environ.get("TTS_NOISE_SCALE", "0.667"))
        self.noise_scale_w = float(os.environ.get("TTS_NOISE_SCALE_W", "0.8"))
        self.length_scale = float(os.environ.get("TTS_LENGTH_SCALE", "1.0"))

    def load(self):
        if self.device == "cuda" and not torch.cuda.is_available():
            self.device = "cpu"

        self.hps = get_hparams_from_file(self.config_path)
        self.symbols = load_vocab(self.vocab_path)

        filter_length = self.hps.data.n_mels if self.hps.data.use_mel else self.hps.data.n_fft // 2 + 1
        segment_size = self.hps.train.segment_size // self.hps.data.hop_length

        self.net_g = SynthesizerTrn(len(self.symbols), filter_length, segment_size, **self.hps.model).to(self.device)
        self.net_g.eval()
        _ = load_checkpoint(self.checkpoint_path, self.net_g, None)

        self.meta = EngineMeta(
            sample_rate=int(self.hps.data.sample_rate),
            device=self.device,
            model_name=self.model_name,
        )

    def _tokenize_ids(self, text: str):
        # EXACTLY like notebook
        text_norm_ids = tokenizer(
            text,
            self.symbols,
            cleaner_names=self.hps.data.text_cleaners,
            language=self.hps.data.language,
        )
        return text_norm_ids

    def _readable_from_ids(self, ids):
        # Your other notebook built readable output via get_itos() only when using torchtext vocab.
        # load_vocab() may return a dict-like or vocab-like object depending on your repo.
        # So keep this safe:
        try:
            itos = self.symbols.get_itos()
            readable = " ".join([itos[i] for i in ids if i < len(itos)]).replace("_", "")
            readable = re.sub(r"\s+", " ", readable).strip()
            return readable
        except Exception:
            # If no itos mapping, just show the ids
            return " ".join(map(str, ids))

    def synthesize(self, text: str, audio_dir: str, base_url: str) -> dict:
        if self.net_g is None:
            raise RuntimeError("Model not loaded")

        t0 = time.time()
        stage1 = text

        # IMPORTANT: do not do extra normalization here; let cleaners/tokenizer handle it
        text_norm_ids = self._tokenize_ids(stage1)

        # Provide stage2+3 as “what model sees”
        stage2 = stage1  # keep raw as "normalized text" to avoid altering your pipeline
        stage3 = self._readable_from_ids(text_norm_ids)

        stn_tst = torch.LongTensor(text_norm_ids)
        x_tst = stn_tst.to(self.device).unsqueeze(0)
        x_tst_lengths = torch.LongTensor([stn_tst.size(0)]).to(self.device)

        with torch.inference_mode():
            out = self.net_g.infer(
                x_tst,
                x_tst_lengths,
                noise_scale=self.noise_scale,
                noise_scale_w=self.noise_scale_w,
                length_scale=self.length_scale,
            )
            audio = out[0][0, 0].data.detach().cpu().float().numpy()

        waveform = audio.astype(np.float32)

        os.makedirs(audio_dir, exist_ok=True)
        filename = f"{uuid.uuid4().hex}.wav"
        path = os.path.join(audio_dir, filename)

        sf.write(path, waveform, self.meta.sample_rate, subtype="PCM_16")

        audio_url = f"{base_url.rstrip('/')}/audio/{filename}"
        waveform_ds = self._downsample_for_json(waveform, target_points=2000)

        return {
            "stage1_raw": stage1,
            "stage2_normalized": stage2,
            "stage3_pronunciation": stage3,
            "stage4_audio_url": audio_url,
            "stage4_waveform": waveform_ds,
            "meta": {
                "sample_rate": self.meta.sample_rate,
                "device": self.meta.device,
                "model_name": self.meta.model_name,
                "seq_len": int(stn_tst.size(0)),
                "elapsed_ms": int((time.time() - t0) * 1000),
                "noise_scale": self.noise_scale,
                "noise_scale_w": self.noise_scale_w,
                "length_scale": self.length_scale,
            },
        }

    def _downsample_for_json(self, waveform: np.ndarray, target_points: int = 2000):
        if waveform.size <= target_points:
            return waveform.astype(np.float32).tolist()
        idx = np.linspace(0, waveform.size - 1, num=target_points).astype(np.int64)
        return waveform[idx].astype(np.float32).tolist()