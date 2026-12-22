"""Make the Anjali scene pictures a template needs, once, with Gemini (GEMINI_API_KEY).

    python tools/anjali_illustrations.py --list-models                    # free: image models this key can use
    python tools/anjali_illustrations.py --scenes rs500_open,amma_bangles # chosen scenes
    python tools/anjali_illustrations.py --template reel_anjali_30s       # everything one Reel needs

Kept outside agent_v2 on purpose: the frozen compliance rule keeps image models out of the agent, and every
word on a frame is drawn by code (agent_v2/anjali_reel.py). Two look references (Anjali and K) are made first
from the original character art and then attached to every scene, so both look the same throughout. Existing
files are kept; delete one to redo it. Output: 1080x1080 JPEGs in assets/anjali/scenes_v2/ and the references in
assets/characters/, committed so the owner can review them.
"""
import argparse
import base64
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from agent_v2 import anjali  # noqa: E402
from agent_v2.anjali_reel import ART, _cover, illustration_prompt, scene_path, segment_scenes  # noqa: E402

MODEL = os.environ.get("ANJALI_IMAGE_MODEL") or "models/gemini-3-pro-image"


def client():
    from google import genai
    from google.genai import types
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(api_version="v1beta"))


def make(prompt, refs, out_path, aspect="1:1", size=ART):
    c = client()
    inputs = [{"type": "text", "text": prompt}]
    for r in refs:
        f = c.files.upload(file=str(r))
        inputs.append({"type": "image", "uri": f.uri, "mime_type": f.mime_type})
    interaction = c.interactions.create(
        model=MODEL, input=inputs,
        generation_config={"max_output_tokens": 32768, "image_config": {"image_size": "2K", "aspect_ratio": aspect}},
        response_modalities=["image", "text"])
    data = None
    for step in interaction.steps:
        if step.type == "model_output" and step.content:
            for part in step.content:
                if part.type == "image":
                    data = part.data
    if not data:
        raise RuntimeError(f"no image returned for {Path(out_path).name}")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(base64.b64decode(data))) as im:
        _cover(im.convert("RGB"), size).save(out_path, quality=93)
    print(f"made {out_path.relative_to(ROOT)}")
    return out_path


def look_references():
    """The two look references, made once from the original art."""
    ip, out = anjali.image_prompts(), []
    for key in ("anjali", "k"):
        p = ROOT / ip["references"][key]
        if not p.exists():
            src = ip["reference_sources"][key]
            make(ip["reference_prompts"][key], [ROOT / src] if src else [], p)
        out.append(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default="reel_anjali_30s")
    ap.add_argument("--scenes", default="", help="comma-separated scene ids; empty = all the template needs")
    ap.add_argument("--candidates", action="store_true", help="make the look candidates for the owner to choose from")
    ap.add_argument("--list-models", action="store_true")
    a = ap.parse_args(argv)
    if a.list_models:
        c = client()      # keep a reference: a temporary client closes itself
        for m in c.models.list():
            if "image" in (m.name or "") or "imagen" in (m.name or ""):
                print(f"{m.name} | {m.display_name} | {m.description}")
        return 0
    if a.candidates:
        ip = anjali.image_prompts()
        for cand in ip["candidates"]:
            p = ROOT / "assets" / "characters" / "candidates" / f"{cand['id']}.jpg"
            if not p.exists():
                make(cand["prompt"], [ROOT / ip["reference_sources"][cand["source"]]] if cand["source"] else [], p)
        return 0
    known = {s["id"] for s in anjali.image_prompts()["scenes"]}
    if a.scenes:
        ids = [s.strip() for s in a.scenes.split(",") if s.strip()]
    else:
        ids = segment_scenes(anjali.load_template(ROOT / "templates" / f"{a.template}.yaml"))
    if set(ids) - known:
        print(f"::error::unknown scenes {sorted(set(ids) - known)}")
        return 1
    todo = [s for s in dict.fromkeys(ids) if not scene_path(s).exists()]
    if todo and not os.environ.get("GEMINI_API_KEY"):
        print(f"::error::{todo} missing and GEMINI_API_KEY is not set")
        return 1
    if todo:
        refs = look_references()
        for sid in todo:
            make(illustration_prompt(sid), refs, scene_path(sid))
    print(f"{len(todo)} scene(s) made with {MODEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
