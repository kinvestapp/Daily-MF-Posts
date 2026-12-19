"""Compliance linter and publish gate for template-built posts (Anjali Reels and carousels, the fund-category
explainer, the series). Free, no API calls.

    issues = lint_template(tpl)                      # every rule, every post, every language version
    ok, reasons = can_publish(tpl, manual=True)       # the only door a publisher may use

lint_template applies, to every on-screen unit, caption, alt text and hashtag set:
  - agent_v2/compliance.lint_text (the frozen v3 banned patterns: guaranteed, NAV, "regulated by SEBI", ...)
  - agent_v2/fund_rules.lint_all (AMC/scheme names, fund calls, returns, projections, %, social-proof
    numbers, testimonials, retention curve, tax, scarcity without onboarding/webinar)
  - hook rules from content/hooks.yaml (requires_any, forbid_digits, allowed_facts)
  - labels: a hypothetical split carries both labels and adds up to 100; a rupee arithmetic example carries
    "For illustration only" in the same segment or slide
  - the footer, disclaimer and illustration note are the hard-coded strings, word for word
  - while compliance/pending_regulation.md is open: status pending_review and auto_publish false
"""
import re
from pathlib import Path

from . import anjali, compliance, fund_rules
from .flags import ROOT, flag, is_paused, pause_reason

PENDING = ROOT / "compliance" / "pending_regulation.md"
APPROVALS = ROOT / "data" / "approvals.json"
FIRST_POST_APPROVAL = "A3"          # owner reviews the first Anjali post before any publish
STATUSES = ("pending_review", "approved")


def regulation_status(path=None):
    """'open' or 'resolved' from the first `status:` line; anything unreadable counts as open."""
    try:
        text = Path(path or PENDING).read_text(encoding="utf-8")
    except OSError:
        return "open"
    m = re.search(r"^status:\s*(\w+)\s*$", text, re.MULTILINE)
    return "resolved" if m and m.group(1).lower() == "resolved" else "open"


def legal_problems(tpl):
    legal = tpl.get("legal") or {}
    probs = []
    if legal.get("footer") != fund_rules.FOOTER:
        probs.append("footer missing or not the hard-coded text")
    if legal.get("disclaimer") != fund_rules.DISCLAIMER:
        probs.append("disclaimer missing or not the hard-coded text")
    if legal.get("illustration_note") != fund_rules.ILLUSTRATION_NOTE:
        probs.append("'For illustration only' note missing")
    return probs


def compliance_block_problems(tpl, regulation=None):
    c = tpl.get("compliance") or {}
    probs = []
    status = c.get("status")
    if status not in STATUSES:
        probs.append(f"compliance.status must be one of {STATUSES}, not {status!r}")
    if c.get("auto_publish") is not False and status != "approved":
        probs.append("auto_publish is on while the template is pending compliance review")
    if (regulation or regulation_status()) == "open":
        if status != "pending_review":
            probs.append("pending SEBI advertisement-code review: template must stay pending_review")
        if c.get("auto_publish") is not False:
            probs.append("pending SEBI advertisement-code review: auto_publish must be false")
    if status == "approved" and not (c.get("reviewed_by") and c.get("reviewed_on")):
        probs.append("approved without reviewed_by and reviewed_on")
    return probs


def _hook_rule_problems(unit, text, hook_lib, lang="en"):
    probs = []
    main = (unit.get("tanglish") if lang == "tanglish" and unit.get("tanglish") else unit.get("on_screen")) or ""
    for h in unit["hooks"]:
        rule = (hook_lib.get(h) or {}).get("lint") or {}
        low = text.lower()
        if rule.get("requires_any") and not any(w.lower() in low for w in rule["requires_any"]):
            probs.append(f"{h} hook must mention one of {rule['requires_any']}")
        if rule.get("forbid_digits") and re.search(r"\d", main):
            probs.append(f"{h} hook may not carry numbers")
        if rule.get("allowed_facts") and not any(f in text for f in rule["allowed_facts"]):
            probs.append(f"{h} hook may only state an allowed regulatory fact")
    return probs


def unit_problems(unit, lang, hook_lib, term_lib):
    text = anjali.unit_text(unit, lang)
    split = unit.get("hypothetical_split")
    has_pct = bool(fund_rules.PERCENT.search(text))
    probs = [f"banned: {p}" for p in compliance.lint_text(text)]
    probs += fund_rules.lint_all(text, allow_percent=bool(split))
    if split or has_pct:
        probs += fund_rules.split_problems(text, split)
    if compliance.NUMBER_EXAMPLE.search(text) and not fund_rules.has_label(text, fund_rules.ILLUSTRATION_NOTE):
        probs.append("number example without 'For illustration only' in the same segment")
    probs += _hook_rule_problems(unit, text, hook_lib, lang)
    for t in unit["terms"]:
        if (term_lib.get(t) or {}).get("on_screen") is False:
            probs.append(f"term {t!r} is an analytics measure and cannot be placed in content")
    return probs


def lint_post(post, root=None):
    hook_lib, _ = anjali.hooks(root)
    term_lib = anjali.terms(root)
    issues = []
    for lang in anjali.languages(post):
        for i, u in enumerate(post["units"]):
            where = f"{post['id']} {u.get('id') or 'slide ' + str(i + 1)} [{lang}]"
            issues += [f"{where}: {p}" for p in unit_problems(u, lang, hook_lib, term_lib)]
    for key in ("caption", "caption_tanglish", "alt_text"):
        if post.get(key):
            text = post[key]
            issues += [f"{post['id']} {key}: banned: {p}" for p in compliance.lint_text(text)]
            issues += [f"{post['id']} {key}: {p}" for p in fund_rules.lint_all(text)]
            if compliance.NUMBER_EXAMPLE.search(text) and not fund_rules.has_label(text, fund_rules.ILLUSTRATION_NOTE):
                issues.append(f"{post['id']} {key}: number example without 'For illustration only'")
    tags = " ".join(anjali.hashtag_sets(root).get(post.get("hashtag_set") or "", []))
    issues += [f"{post['id']} hashtags: {p}" for p in fund_rules.lint_all(tags)]
    return issues


def lint_template(tpl, root=None, regulation=None):
    """Every compliance issue in a template (empty list = clean)."""
    issues = [f"{tpl.get('id')}: {p}" for p in legal_problems(tpl) + compliance_block_problems(tpl, regulation)]
    if not tpl.get("flag"):
        issues.append(f"{tpl.get('id')}: no feature flag")
    issues += [f"{tpl.get('id')}: {p}" for p in anjali.structure_problems(tpl, root)]
    for post in anjali.posts(tpl):
        issues += lint_post(post, root)
    return issues


def _approval(aid, path=None):
    import json
    try:
        for a in json.loads(Path(path or APPROVALS).read_text(encoding="utf-8")):
            if a.get("id") == aid:
                return a.get("status")
    except (OSError, ValueError):
        pass
    return None


def can_publish(tpl, manual=False, profile_ok=None, approvals_path=None, regulation=None):
    """(ok, reasons). Every condition must hold; any one missing blocks the post.

    manual: a person pressed publish for this post (auto_publish is not needed then).
    profile_ok: result of agent_v2.profile_check for this run (None = not run; blocks when the check's flag is on).
    """
    reasons = []
    if is_paused():
        reasons.append(f"paused ({pause_reason()})")
    if not tpl.get("flag") or not flag(tpl["flag"], False):
        reasons.append(f"feature flag {tpl.get('flag')!r} is off")
    if (regulation or regulation_status()) != "resolved":
        reasons.append("SEBI Common Advertisement Code review is pending (compliance/pending_regulation.md)")
    c = tpl.get("compliance") or {}
    if c.get("status") != "approved":
        reasons.append("template is pending compliance review")
    if not manual and c.get("auto_publish") is not True:
        reasons.append("auto_publish is off: a person must publish this post")
    if _approval(FIRST_POST_APPROVAL, approvals_path) != "approved":
        reasons.append(f"first Anjali post not yet reviewed by the owner (approval {FIRST_POST_APPROVAL})")
    if flag("profile_disclosure_check", False) and profile_ok is not True:
        reasons.append("profile disclosure check has not passed this run")
    issues = lint_template(tpl, regulation=regulation)
    if issues:
        reasons.append(f"{len(issues)} compliance issue(s): {issues[0]}")
    return (not reasons), reasons


if __name__ == "__main__":
    import sys
    bad = 0
    for name, t in anjali.load_all().items():
        found = lint_template(t)
        bad += len(found)
        print(f"{name}: {'clean' if not found else str(len(found)) + ' issue(s)'}")
        for i in found:
            print(f"  - {i}")
    sys.exit(1 if bad else 0)
