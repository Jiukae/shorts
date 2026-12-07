"""Turn AI keyframes into short motion clips with LTX-Video (image-to-video), locally on CPU.

Each AI shot in scenes.json with a "video_prompt" is animated from its keyframe image
(ai_images/<image>) into ai_video/<shot id>.mp4 (default 65 frames = 2.7 s at 24 fps, 512x896).

Usage: python tools/gen_video.py <project_dir> [--only s1a,s2a] [--frames 65] [--seed 7]
Model: Lightricks LTX-Video 2B distilled (ltxv-2b-0.9.8-distilled), T5-v1.1-XXL text encoder.
License: LTX-Video Open Weights License (free use for entities under $10M annual revenue).
The text encoder (~9.5 GB) and the video model do not fit in RAM together, so prompts are encoded
first, the encoder is freed, and then the clips are generated.
"""
import argparse, gc, json, os, time
from pathlib import Path

import torch
from huggingface_hub import hf_hub_download, snapshot_download
from PIL import Image

REPO = "Lightricks/LTX-Video"
CKPT = "ltxv-2b-0.9.8-distilled.safetensors"
T5_REPO = "THUDM/CogVideoX-2b"
DISTILLED_TIMESTEPS = [1000, 993, 987, 981, 975, 909, 725, 0.03]

ap = argparse.ArgumentParser()
ap.add_argument("project")
ap.add_argument("--only", default="")
ap.add_argument("--frames", type=int, default=65)
ap.add_argument("--width", type=int, default=512)
ap.add_argument("--height", type=int, default=896)
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--force", action="store_true")
args = ap.parse_args()

proj = Path(args.project)
cfg = json.loads((proj / "scenes.json").read_text())
out = proj / "ai_video"; out.mkdir(exist_ok=True)
only = set(filter(None, args.only.split(",")))
shots = [s for s in cfg["shots"] if s.get("type") == "ai" and s.get("video_prompt")
         and (not only or s["id"] in only) and (args.force or not (out / f"{s['id']}.mp4").exists())]
if not shots:
    print("all motion clips present"); raise SystemExit(0)

torch.set_num_threads(os.cpu_count())
base = snapshot_download(REPO, allow_patterns=["model_index.json", "scheduler/*", "tokenizer/*"])

# 1) prompt embeddings (T5-XXL), then free the encoder
emb_path = proj / "build" / "ltx_embeds.pt"
emb_path.parent.mkdir(parents=True, exist_ok=True)
cache = torch.load(emb_path) if emb_path.exists() else {}
# encode every prompt of the project at once (even with --only) so the 9.5 GB encoder loads once
need = [s for s in cfg["shots"] if s.get("type") == "ai" and s.get("video_prompt")
        and s["video_prompt"] not in cache]
if need:
    from transformers import T5EncoderModel, T5TokenizerFast
    tok = T5TokenizerFast.from_pretrained(base, subfolder="tokenizer")
    # same T5-v1.1-XXL encoder LTX uses, but stored in bf16 (9.5 GB instead of 19 GB), Apache-2.0
    t5 = snapshot_download(T5_REPO, allow_patterns=["text_encoder/*"])
    enc = T5EncoderModel.from_pretrained(t5, subfolder="text_encoder", torch_dtype=torch.bfloat16)
    for s in need:
        t = tok(s["video_prompt"], padding="max_length", max_length=128, truncation=True,
                add_special_tokens=True, return_tensors="pt")
        with torch.no_grad():
            e = enc(t.input_ids, attention_mask=t.attention_mask)[0]
        cache[s["video_prompt"]] = (e.to(torch.bfloat16), t.attention_mask)
    torch.save(cache, emb_path)
    del enc; gc.collect()
    print(f"encoded {len(need)} prompts", flush=True)

# 2) video model
from diffusers import AutoencoderKLLTXVideo, LTXConditionPipeline, LTXVideoTransformer3DModel
from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXVideoCondition
from diffusers.utils import export_to_video

ckpt = hf_hub_download(REPO, CKPT)
transformer = LTXVideoTransformer3DModel.from_single_file(ckpt, torch_dtype=torch.bfloat16)
vae = AutoencoderKLLTXVideo.from_single_file(ckpt, torch_dtype=torch.bfloat16)
pipe = LTXConditionPipeline.from_pretrained(base, transformer=transformer, vae=vae, text_encoder=None,
                                            tokenizer=None, torch_dtype=torch.bfloat16)
pipe.vae.enable_tiling()
# the distilled model runs on a fixed, already-shifted schedule: use the timesteps exactly as given
from diffusers import FlowMatchEulerDiscreteScheduler
pipe.scheduler = FlowMatchEulerDiscreteScheduler.from_config(
    pipe.scheduler.config, use_dynamic_shifting=False, shift=1.0, shift_terminal=None)

for s in shots:
    img_name = s.get("image") or f"{s['id']}_s{s['seed']}.jpg"
    key = Image.open(proj / "ai_images" / img_name).convert("RGB")
    # center-crop the 768x1344 keyframe to the clip's aspect, then resize
    W0, H0 = key.size
    tgt = args.width / args.height
    if W0 / H0 > tgt:
        nw = int(H0 * tgt); key = key.crop(((W0 - nw) // 2, 0, (W0 - nw) // 2 + nw, H0))
    else:
        nh = int(W0 / tgt); key = key.crop((0, (H0 - nh) // 2, W0, (H0 - nh) // 2 + nh))
    key = key.resize((args.width, args.height), Image.LANCZOS)
    e, m = cache[s["video_prompt"]]
    t0 = time.time()
    frames = pipe(conditions=[LTXVideoCondition(image=key, frame_index=0)],
                  prompt_embeds=e, prompt_attention_mask=m,
                  width=args.width, height=args.height, num_frames=args.frames,
                  timesteps=DISTILLED_TIMESTEPS, guidance_scale=1.0,
                  decode_timestep=0.05, decode_noise_scale=0.025, image_cond_noise_scale=0.0,
                  generator=torch.Generator().manual_seed(s.get("video_seed", args.seed))).frames[0]
    export_to_video(frames, str(out / f"{s['id']}.mp4"), fps=24)
    print(f"{s['id']}.mp4 {len(frames)} frames {time.time() - t0:.0f}s", flush=True)
