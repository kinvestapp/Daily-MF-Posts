"""Compliance and brand protection (section 'Never change' in docs/v3-plan.md).

These tests read the FROZEN baseline in tests/compliance_baseline.json. Agent-authored PRs may not edit the
baseline, this test, tools/compliance_guard.py or the guard workflow (compliance-guard.yml fails them), and
may only ADD lines to agent_v2/compliance.py. So the rules can only ever get stricter.
"""
import ast
import json
from pathlib import Path

from agent_v2 import comments, compliance, content, hooks, pipeline, render

ROOT = Path(__file__).resolve().parent.parent
BASE = json.loads((ROOT / "tests" / "compliance_baseline.json").read_text(encoding="utf-8"))


def test_banned_patterns_only_grow():
    missing = [p for p in BASE["banned_patterns"] if p not in compliance.BANNED_PATTERNS]
    assert not missing, f"compliance patterns were removed or loosened: {missing}"


def test_known_violations_are_caught():
    for text in BASE["must_be_caught"]:
        assert compliance.lint_text(text), f"linter no longer catches: {text!r}"


def test_number_examples_need_illustration_note():
    post = {"caption": "Rs 5,000 x 12 x 10 = Rs 6,00,000 of your own savings.", "slides": []}
    assert compliance.lint_post(post)
    post["caption"] += " For illustration only."
    assert not compliance.lint_post(post)


def test_footer_is_hard_coded_and_exact():
    assert compliance.REQUIRED_FOOTER == BASE["required_footer"]
    assert render.FOOTER_ID == BASE["footer_id"]
    assert render.FOOTER_RISK == BASE["footer_risk"]
    assert BASE["footer_id"] in pipeline.CAPTION_FOOTER
    assert BASE["footer_risk"] in pipeline.CAPTION_FOOTER
    # the footer is template text: render.py draws it from the constants, never from model output
    src = (ROOT / "agent_v2" / "render.py").read_text(encoding="utf-8")
    assert "FOOTER_ID" in src and "FOOTER_RISK" in src


def test_writer_and_reply_rules_intact():
    for rule in BASE["writer_rules_must_contain"]:
        assert rule in content.RULES, f"writer rule weakened or removed: {rule!r}"
    for rule in BASE["comment_rules_must_contain"]:
        assert rule in comments.SYSTEM, f"comment reply rule weakened or removed: {rule!r}"


def test_no_negative_emotion_hooks():
    bad = set(hooks.HOOKS) & set(BASE["forbidden_hooks"])
    assert not bad, f"forbidden hook types present: {bad}"


def test_image_text_is_rendered_by_code():
    """No image-generation client inside the agent: every word in an image is drawn by HTML/CSS."""
    for f in (ROOT / "agent_v2").glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for n in names:
                for banned in BASE["forbidden_imports_in_agent"]:
                    assert not (n == banned or n.startswith(banned + ".")), f"{f.name} imports {n}"


def test_queue_posts_pass_the_linter():
    for f in sorted((ROOT / "content_queue").glob("*.json")):
        post = json.loads(f.read_text(encoding="utf-8"))
        assert not compliance.lint_post(post), f"{f.name}: {compliance.lint_post(post)}"


def test_guard_protects_itself():
    from tools import compliance_guard
    for p in ("tests/compliance_baseline.json", "tests/test_compliance_guard.py",
              ".github/workflows/compliance-guard.yml", "tools/compliance_guard.py"):
        assert p in compliance_guard.FROZEN
    assert "agent_v2/compliance.py" in compliance_guard.ADD_ONLY


def test_guard_allows_stricter_and_blocks_looser():
    from tools import compliance_guard as g
    old = 'BANNED_PATTERNS = ["a", "b"]\nREQUIRED_FOOTER = ["x"]\n'
    assert g.stricter_problems(old, 'BANNED_PATTERNS = [\n    "a",\n    "b",\n    "c",\n]\nREQUIRED_FOOTER = ["x"]\n') == []
    assert g.stricter_problems(old, 'BANNED_PATTERNS = ["a"]\nREQUIRED_FOOTER = ["x"]\n')
    assert g.stricter_problems(old, 'BANNED_PATTERNS = ["a", "b"]\nREQUIRED_FOOTER = []\n')
    assert g.stricter_problems(old, 'BANNED_PATTERNS = list(x)\nREQUIRED_FOOTER = ["x"]\n')
    assert g.is_agent("claude/x", "me", "") and g.is_agent("main", "me", "Co-Authored-By: Claude")
    assert not g.is_agent("owner-fix", "kinvestapp", "fix typo")
