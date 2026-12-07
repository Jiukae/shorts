"""Channel profile-picture drafts: the series mascot (baby panda from scenes.json) with a planet Earth,
generated locally with SDXL Lightning + IP-Adapter (same models as gen_images.py).

Usage: python tools/gen_avatar.py <project_dir> <out_dir>
Writes <out_dir>/avatar_<name>_s<seed>.png (832x832; YouTube crops profile pictures to a circle, so the
subject is kept centered with margin).
"""
import json, os, sys, time
from pathlib import Path

import torch
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler
from PIL import Image

proj, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
cfg = json.loads((proj / "scenes.json").read_text())
char = cfg["character"]
style = "3D animated film still, soft volumetric lighting, highly detailed, centered composition, symmetrical, icon"
neg = cfg["ai_negative"] + ", cropped, cut off, frame, border, multiple pandas"

SHOTS = [  # name, seeds, prompt, ipa scale (0 = no mascot)
    ("hug", [11, 12], f"the {char}, hugging a glowing planet Earth globe with both arms, front view, "
     "deep blue starry space background, sparkles, cute happy face", 0.5),
    ("peek", [21, 22], f"the {char}, peeking out from behind a big planet Earth, only head and paws visible, "
     "front view, deep blue starry night background, sparkles", 0.5),
    ("earth", [31], "stylized planet Earth, blue oceans, green continents, white clouds, soft glow, tiny stars, "
     "flat vector icon, simple shapes, dark navy background", 0.0),
]

torch.set_num_threads(os.cpu_count())
pipe = StableDiffusionXLPipeline.from_pretrained("Lykon/dreamshaper-xl-lightning", variant="fp16",
                                                 torch_dtype=torch.bfloat16)
pipe.scheduler = DPMSolverMultistepScheduler.from_config(
    pipe.scheduler.config, algorithm_type="sde-dpmsolver++", use_karras_sigmas=True)
from transformers import CLIPVisionModelWithProjection
pipe.image_encoder = CLIPVisionModelWithProjection.from_pretrained(
    "h94/IP-Adapter", subfolder="models/image_encoder", torch_dtype=torch.bfloat16)
pipe.load_ip_adapter("h94/IP-Adapter", subfolder="sdxl_models", weight_name="ip-adapter-plus_sdxl_vit-h.safetensors")
pipe.to(torch.bfloat16)
ref = Image.open(proj / cfg["reference_image"]).convert("RGB")

for name, seeds, prompt, ipa in SHOTS:
    for seed in seeds:
        dst = out / f"avatar_{name}_s{seed}.png"
        if dst.exists():
            continue
        t = time.time()
        pipe.set_ip_adapter_scale(ipa)
        img = pipe(f"{prompt}, {style}", negative_prompt=neg, num_inference_steps=6, guidance_scale=1.8,
                   width=832, height=832, generator=torch.Generator().manual_seed(seed),
                   ip_adapter_image=ref).images[0]
        img.save(dst)
        print(f"{dst.name} {time.time() - t:.0f}s", flush=True)
