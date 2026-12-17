"""Make the Anjali scene illustrations a template needs, once, with Gemini (GEMINI_API_KEY).

    python tools/anjali_illustrations.py --template reel_anjali_30s

Kept outside agent_v2 on purpose: the frozen compliance rule keeps image models out of the agent, and every
word on a frame is drawn by code (agent_v2/anjali_reel.py). Each prompt is the frozen base prompt from
content/image_prompts.yaml (no text, no logos, Anjali central, K once bottom-left, overlay zones clear) plus the
scene, with both character reference images attached. Existing files are kept; delete one to redo it.
Output: assets/anjali/scenes/<scene>.png at 960x1200 (4:5), committed so the owner can review them.
"""
import argparse
import base64
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from agent_v2 import anjali  # noqa: E402
from agent_v2.anjali_reel import ILLU, _cover, illustration_prompt, scene_path, segment_scenes  # noqa: E402

MODEL = os.environ.get("ANJALI_IMAGE_MODEL", "models/gemini-3.1-flash-lite-image")


def generate(scene_id, out_path):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(api_version="v1beta"))
    refs = anjali.image_prompts()["references"]
    inputs = [{"type": "text", "text": illustration_prompt(scene_id)}]
    for key in ("anjali", "k"):
        f = client.files.upload(file=str(ROOT / refs[key]))
        inputs.append({"type": "image", "uri": f.uri, "mime_type": f.mime_type})
    interaction = client.interactions.create(
        model=MODEL, input=inputs,
        generation_config={"temperature": 0.8, "max_output_tokens": 65536, "thinking_level": "minimal",
                           "image_config": {"image_size": "1K", "aspect_ratio": "4:5"}},
        response_modalities=["image", "text"])
    data = None
    for step in interaction.steps:
        if step.type == "model_output" and step.content:
            for part in step.content:
                if part.type == "image":
                    data = part.data
    if not data:
        raise RuntimeError(f"no image returned for scene {scene_id}")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(data))
    with Image.open(out_path) as im:
        _cover(im.convert("RGB"), (ILLU[2] - ILLU[0], ILLU[3] - ILLU[1])).save(out_path, "PNG")
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default="reel_anjali_30s")
    a = ap.parse_args(argv)
    tpl = anjali.load_template(ROOT / "templates" / f"{a.template}.yaml")
    made = 0
    for sid in dict.fromkeys(segment_scenes(tpl)):
        p = scene_path(sid)
        if p.exists():
            continue
        if not os.environ.get("GEMINI_API_KEY"):
            print(f"::error::{p.name} is missing and GEMINI_API_KEY is not set")
            return 1
        print(f"generating {sid}")
        generate(sid, p)
        made += 1
    print(f"{made} illustration(s) made")
    return 0


if __name__ == "__main__":
    sys.exit(main())
