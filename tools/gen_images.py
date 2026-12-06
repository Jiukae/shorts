"""Generate AI still images for scenes with a local SDXL Lightning model (CPU, bf16).

Usage: python tools/gen_images.py <project_dir> [--only id1,id2] [--seeds 2]
Reads <project_dir>/scenes.json, writes <project_dir>/ai_images/<id>_s<seed>.jpg
Model: Lykon/dreamshaper-xl-lightning (openrail++, commercial use allowed).
"""
import argparse, json, os, time
from pathlib import Path
import torch
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler

ap = argparse.ArgumentParser()
ap.add_argument("project")
ap.add_argument("--only", default="")
ap.add_argument("--seeds", type=int, default=1)
ap.add_argument("--steps", type=int, default=6)
ap.add_argument("--cfg", type=float, default=1.8)
args = ap.parse_args()

proj = Path(args.project)
cfg = json.loads((proj / "scenes.json").read_text())
style = cfg["ai_style"]
neg = cfg["ai_negative"]
out = proj / "ai_images"; out.mkdir(exist_ok=True)
only = set(filter(None, args.only.split(",")))

todo = [sh for sh in cfg["shots"] if sh.get("type") == "ai" and (not only or sh["id"] in only)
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

for shot in todo:
    for s in range(args.seeds):
        seed = shot.get("seed", 1000) + s
        dst = out / f"{shot['id']}_s{seed}.jpg"
        if dst.exists():
            continue
        t = time.time()
        img = pipe(f"{shot['prompt']}, {shot.get('style', style)}",
                   negative_prompt=neg + shot.get("negative_extra", ""),
                   num_inference_steps=args.steps, guidance_scale=args.cfg,
                   width=768, height=1344,
                   generator=torch.Generator().manual_seed(seed)).images[0]
        img.save(dst, quality=94)
        print(f"{dst.name} {time.time()-t:.0f}s", flush=True)
