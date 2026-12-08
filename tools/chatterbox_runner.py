"""Runs INSIDE the Chatterbox venv (C:/pinokio/api/chatterbox-tts-pinokio/app/env). Called by commentary/expressive.py:
    python chatterbox_runner.py job.json
job = {"ref_wav": path | null, "out_dir": path, "lines": [{"id", "text", "exaggeration", "cfg_weight", "seed", "turbo"}]}
Loads each model once (original: emotion via exaggeration / cfg_weight; turbo: lines with [laugh] [sigh] [chuckle] tags),
writes <out_dir>/<id>.wav and prints one JSON line {"done": [...], "failed": {id: error}}. Chatterbox is MIT licensed."""
import json
import sys
from pathlib import Path


def main(job_path: str) -> None:
    import torch
    import torchaudio as ta
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    out = Path(job["out_dir"]); out.mkdir(parents=True, exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    ref = job.get("ref_wav")
    models = {}
    done, failed = [], {}

    def model(turbo: bool):
        k = "turbo" if turbo else "original"
        if k not in models:
            models.clear()
            if dev == "cuda":
                torch.cuda.empty_cache()
            if turbo:
                from chatterbox.tts_turbo import ChatterboxTurboTTS
                models[k] = ChatterboxTurboTTS.from_pretrained(dev)
            else:
                from chatterbox.tts import ChatterboxTTS
                models[k] = ChatterboxTTS.from_pretrained(dev)
        return models[k]

    lines = sorted(job["lines"], key=lambda l: bool(l.get("turbo")))      # one model switch at most
    for l in lines:
        try:
            m = model(bool(l.get("turbo")))
            torch.manual_seed(int(l.get("seed", 0)))
            r = l.get("ref_wav") or ref                                      # a line may bring its own speaker's voice
            kw = {"audio_prompt_path": r} if r else {}
            if l.get("turbo"):
                wav = m.generate(l["text"], **kw)
            else:
                wav = m.generate(l["text"], exaggeration=float(l.get("exaggeration", 0.5)), cfg_weight=float(l.get("cfg_weight", 0.5)), **kw)
            ta.save(str(out / f"{l['id']}.wav"), wav.cpu(), m.sr)
            done.append(l["id"])
        except Exception as e:                                             # one bad line must not lose the batch
            failed[l["id"]] = str(e)[:200]
    print(json.dumps({"done": done, "failed": failed}))


if __name__ == "__main__":
    main(sys.argv[1])
