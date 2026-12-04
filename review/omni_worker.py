"""Omni (video + AUDIO) watcher worker. Runs ONLY in .venv-omni (Python 3.12, torch 2.8 cu128, transformers 4.51).
Usage: .venv-omni/Scripts/python review/omni_worker.py job.json out.json
job.json: {"model_dir": "...", "jobs": [{"id": "...", "video": "cut.mp4", "prompt": "..."}]}
The model sees 1 fps frames + the matching 1 s audio segments (MiniCPM-o 'omni' half-duplex mode), text out only (no TTS)."""
import json
import sys
import time

import torch
from transformers import AutoModel


def load(model_dir: str):
    """LLM (8B) quantized to 4-bit NF4 (bitsandbytes); vision + audio encoders stay bf16 so seeing/hearing is unchanged.
    Everything on GPU 0 (this model's custom code cannot run with CPU-offloaded layers). TTS off: text verdicts only."""
    from transformers import BitsAndBytesConfig
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                           bnb_4bit_use_double_quant=True,
                           llm_int8_skip_modules=["vpm", "apm", "resampler", "audio_projection_layer", "tts", "lm_head"])
    model = AutoModel.from_pretrained(
        model_dir, trust_remote_code=True, attn_implementation="sdpa", torch_dtype=torch.bfloat16,
        device_map={"": 0}, quantization_config=q,
        init_vision=True, init_audio=True, init_tts=False)
    return model.eval()


def run(model, video: str, prompt: str, max_new_tokens=600):
    from minicpmo.utils import get_video_frame_audio_segments
    frames, audios, stacked = get_video_frame_audio_segments(video, stack_frames=1)
    contents = []
    for i in range(len(frames)):
        contents.append(frames[i])
        contents.append(audios[i])
        if stacked is not None and stacked[i] is not None:
            contents.append(stacked[i])
    contents.append(prompt)
    msgs = [{"role": "user", "content": contents}]
    with torch.inference_mode():
        return model.chat(msgs=msgs, max_new_tokens=max_new_tokens, do_sample=False, use_tts_template=False,
                          enable_thinking=False, omni_mode=True, generate_audio=False, max_slice_nums=1)


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    t0 = time.time()
    model = load(job["model_dir"])
    out = {"load_s": round(time.time() - t0, 1), "results": []}
    for j in job["jobs"]:
        t1 = time.time()
        try:
            txt = run(model, j["video"], j["prompt"])
            out["results"].append({"id": j["id"], "text": txt, "s": round(time.time() - t1, 1)})
        except Exception as e:  # keep going; report per-job failure
            import traceback
            out["results"].append({"id": j["id"], "error": f"{type(e).__name__}: {str(e)[:200]} | " + " > ".join(traceback.format_exc().splitlines()[-6:])[:900]})
        json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), indent=1)  # incremental
    json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
