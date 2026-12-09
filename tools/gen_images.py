"""Generate AI keyframe images for scenes with a local SDXL Lightning model (CPU, bf16).

Character consistency: when scenes.json has "reference_image", every shot that shows the
character (ipa != false) is conditioned on that image with IP-Adapter Plus (SDXL), and "{C}" in a
prompt is replaced with the shared character description, so all pandas share one design.

Usage: python tools/gen_images.py <project_dir> [--only id1,id2] [--seeds 2] [--ipa-scale 0.55]
Reads <project_dir>/scenes.json, writes <project_dir>/ai_images/<id>_s<seed>.jpg
Models: Lykon/dreamshaper-xl-lightning (openrail++), h94/IP-Adapter (apache-2.0).
"""
import argparse, json, os, time
from pathlib import Path

import torch
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("project")
ap.add_argument("--only", default="")
ap.add_argument("--seeds", type=int, default=1)
ap.add_argument("--steps", type=int, default=6)
ap.add_argument("--cfg", type=float, default=1.8)
ap.add_argument("--ipa-scale", type=float, default=0.55)
args = ap.parse_args()

proj = Path(args.project)
cfg = json.loads((proj / "scenes.json").read_text())
if not any(sh.get("type") == "ai" for sh in cfg["shots"]):
    print("no AI shots in this project")
    raise SystemExit(0)
style = cfg["ai_style"]
neg = cfg["ai_negative"]
char = cfg.get("character", "")
out = proj / "ai_images"; out.mkdir(exist_ok=True)
only = set(filter(None, args.only.split(",")))

todo = [sh for sh in cfg["shots"] if sh.get("type") == "ai" and "prompt" in sh
        and (not only or sh["id"] in only)
        and not all((out / f"{sh['id']}_s{sh.get('seed', 1000) + s}.jpg").exists() for s in range(args.seeds))
        and not (sh.get("image") and (out / sh["image"]).exists())]
if not todo:
    print("all AI images present")
    raise SystemExit(0)

torch.set_num_threads(os.cpu_count())
pipe = StableDiffusionXLPipeline.from_pretrained(
    "Lykon/dreamshaper-xl-lightning", variant="fp16", torch_dtype=torch.bfloat16)
pipe.scheduler = DPMSolverMultistepScheduler.from_config(
    pipe.scheduler.config, algorithm_type="sde-dpmsolver++", use_karras_sigmas=True)

ref = None
if cfg.get("reference_image") and any(sh.get("ipa", True) for sh in todo):
    from transformers import CLIPVisionModelWithProjection
    enc = CLIPVisionModelWithProjection.from_pretrained(
        "h94/IP-Adapter", subfolder="models/image_encoder", torch_dtype=torch.bfloat16)
    pipe.image_encoder = enc
    pipe.load_ip_adapter("h94/IP-Adapter", subfolder="sdxl_models",
                         weight_name="ip-adapter-plus_sdxl_vit-h.safetensors")
    pipe.to(torch.bfloat16)
    ref = Image.open(proj / cfg["reference_image"]).convert("RGB")

for shot in todo:
    use_ipa = ref is not None and shot.get("ipa", True)
    for s in range(args.seeds):
        seed = shot.get("seed", 1000) + s
        dst = out / f"{shot['id']}_s{seed}.jpg"
        if dst.exists():
            continue
        t = time.time()
        kw = {}
        if ref is not None:
            pipe.set_ip_adapter_scale(shot.get("ipa_scale", args.ipa_scale) if use_ipa else 0.0)
            kw["ip_adapter_image"] = ref
        prompt = shot["prompt"].replace("{C}", char)
        img = pipe(f"{prompt}, {shot.get('style', style)}",
                   negative_prompt=neg + shot.get("negative_extra", ""),
                   num_inference_steps=args.steps, guidance_scale=args.cfg,
                   width=768, height=1344,
                   generator=torch.Generator().manual_seed(seed), **kw).images[0]
        img.save(dst, quality=94)
        print(f"{dst.name} {time.time()-t:.0f}s ipa={use_ipa}", flush=True)
