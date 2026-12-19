"""Anjali content series: load the hook/term library and the templates, and map each post to what it uses.

Free (no API calls). Templates are data in templates/*.yaml; the library is content/hooks.yaml,
content/terms.yaml, content/image_prompts.yaml and content/hashtags.yaml.

A template holds one or more publishable posts:
  format reel + `segments`   -> one post (the template itself)
  `episodes`                 -> one post per episode (series)
  `posts`                    -> one post per entry (carousels), each ending with `closing_slide`
Each post is normalised to {"id", "format", "units": [...], "caption", "caption_tanglish", "hashtags",
"alt_text"}, where a unit is one Reel segment or carousel slide with its hooks, terms and on-screen text.

Nothing here publishes. Publishing is gated by agent_v2/anjali_gate.can_publish (flag, owner review,
pending regulation, linter, first-post approval).
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
TEMPLATES = ROOT / "templates"

# Fields of a unit that are shown on screen. `tanglish` replaces `on_screen` in the Tanglish version.
SCREEN_FIELDS = ("labels", "split_text", "overlay_series")


def _yaml(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def hooks(root=None):
    d = _yaml((Path(root) if root else ROOT) / "content" / "hooks.yaml")
    return {h["id"]: h for h in d["hooks"]}, set(d.get("excluded", []))


def terms(root=None):
    d = _yaml((Path(root) if root else ROOT) / "content" / "terms.yaml")
    return {t["id"]: t for t in d["terms"]}


def hashtag_sets(root=None):
    return _yaml((Path(root) if root else ROOT) / "content" / "hashtags.yaml")["sets"]


def image_prompts(root=None):
    return _yaml((Path(root) if root else ROOT) / "content" / "image_prompts.yaml")


def template_paths(root=None):
    return sorted(((Path(root) if root else ROOT) / "templates").glob("*.yaml"))


def load_template(path):
    return _yaml(path)


def load_all(root=None):
    return {p.stem: load_template(p) for p in template_paths(root)}


def _unit(raw, default_hooks=()):
    return {
        "id": raw.get("id"),
        "hooks": list(raw.get("hooks") or default_hooks),
        "terms": list(raw.get("terms") or []),
        "on_screen": raw.get("on_screen", ""),
        "tanglish": raw.get("tanglish"),
        "labels": list(raw.get("labels") or []),
        "split_text": raw.get("split_text"),
        "hypothetical_split": raw.get("hypothetical_split"),
        "overlay_series": raw.get("overlay_series"),
        "start": raw.get("start"),
        "end": raw.get("end"),
    }


def _post(tpl, pid, raw_units, src, default_hooks=()):
    return {
        "id": pid,
        "template": tpl["id"],
        "format": src.get("format", tpl.get("format")),
        "units": [_unit(u, default_hooks) for u in raw_units],
        "caption": src.get("caption", ""),
        "caption_tanglish": src.get("caption_tanglish"),
        "hashtag_set": src.get("hashtag_set"),
        "alt_text": src.get("alt_text", ""),
    }


def posts(tpl):
    """Every publishable post in a template, normalised (see module doc)."""
    if tpl.get("episodes"):
        return [_post(tpl, f"{tpl['id']}.{ep['id']}", ep["segments"], ep) for ep in tpl["episodes"]]
    if tpl.get("posts"):
        closing = tpl.get("closing_slide")
        out = []
        for p in tpl["posts"]:
            slides = list(p["slides"]) + ([closing] if closing else [])
            out.append(_post(tpl, f"{tpl['id']}.{p['id']}", slides, p, default_hooks=()))
        return out
    return [_post(tpl, tpl["id"], tpl.get("segments") or [], tpl)]


def languages(post):
    """'en' always; 'tanglish' when every unit with on-screen text has a Tanglish line."""
    langs = ["en"]
    if post["units"] and all(u.get("tanglish") for u in post["units"] if u.get("on_screen")):
        langs.append("tanglish")
    return langs


def unit_text(unit, lang="en"):
    """All on-screen text of one unit in one language version."""
    main = unit.get("tanglish") if lang == "tanglish" and unit.get("tanglish") else unit.get("on_screen", "")
    parts = [main] + list(unit.get("labels") or [])
    parts += [unit[k] for k in ("split_text", "overlay_series") if unit.get(k)]
    return "\n".join(p for p in parts if p)


def post_texts(post, root=None):
    """(label, text) for everything a viewer can read: overlays in each language, captions, alt text, hashtags."""
    out = []
    for lang in languages(post):
        for i, u in enumerate(post["units"]):
            out.append((f"{post['id']} {u.get('id') or 'slide ' + str(i + 1)} [{lang}]", unit_text(u, lang)))
    for key in ("caption", "caption_tanglish", "alt_text"):
        if post.get(key):
            out.append((f"{post['id']} {key}", post[key]))
    if post.get("hashtag_set"):
        tags = hashtag_sets(root).get(post["hashtag_set"])
        out.append((f"{post['id']} hashtags", " ".join(tags or [])))
    return out


def post_map(post):
    """{"hooks": [...], "terms": [...]} that one post uses, in first-use order."""
    hs, ts = [], []
    for u in post["units"]:
        hs += [h for h in u["hooks"] if h not in hs]
        ts += [t for t in u["terms"] if t not in ts]
    return {"hooks": hs, "terms": ts}


POST_MAP = CONTENT / "post_map.json"


def build_post_map(root=None):
    """{post id: {"template", "format", "hooks", "terms", "languages"}} for every post in every template."""
    out = {}
    for name, tpl in load_all(root).items():
        for p in posts(tpl):
            out[p["id"]] = {"template": name, "format": p["format"], **post_map(p), "languages": languages(p)}
    return out


def write_post_map(root=None):
    import json
    path = (Path(root) if root else ROOT) / "content" / "post_map.json"
    path.write_text(json.dumps(build_post_map(root), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def structure_problems(tpl, root=None):
    """Library and shape checks (no content rules; those are in anjali_gate.lint_template)."""
    hk, excluded = hooks(root)
    tm = terms(root)
    sets = hashtag_sets(root)
    probs = []
    for p in posts(tpl):
        if not p["units"]:
            probs.append(f"{p['id']}: no segments or slides")
        if not p["caption"]:
            probs.append(f"{p['id']}: no caption")
        if not p["alt_text"]:
            probs.append(f"{p['id']}: no alt text")
        if p["hashtag_set"] not in sets:
            probs.append(f"{p['id']}: unknown hashtag set {p['hashtag_set']!r}")
        for u in p["units"]:
            for h in u["hooks"]:
                if h in excluded:
                    probs.append(f"{p['id']}: excluded hook {h!r}")
                elif h not in hk:
                    probs.append(f"{p['id']}: unknown hook {h!r}")
            for t in u["terms"]:
                if t not in tm:
                    probs.append(f"{p['id']}: unknown term {t!r}")
        m = post_map(p)
        if not m["hooks"]:
            probs.append(f"{p['id']}: maps to no hook")
        if p["format"] == "reel":
            ends = [u["end"] for u in p["units"]]
            starts = [u["start"] for u in p["units"]]
            if starts and (starts[0] != 0 or any(a != b for a, b in zip(ends, starts[1:]))):
                probs.append(f"{p['id']}: segments are not contiguous")
    return probs


if __name__ == "__main__":
    import sys
    if "--write-map" in sys.argv:
        print(f"wrote {write_post_map()}")
    for n, t in load_all().items():
        for prob in structure_problems(t):
            print(f"{n}: {prob}")
