"""Fund-content rules (stricter than agent_v2/compliance.py, never looser). Free, no API calls.

The fund-category explainer is the only approved format for fund-related content: categories explained
generically, hypothetical splits with both labels, contributions only, a "questions to ask" checklist in place
of recommendations, and no AMC or scheme names anywhere (overlays, captions, alt text, hashtags, replies).

    issues = lint_text(text)                         # names, fund-context verbs, returns, projections, %
    issues = lint_text(text, allow_percent=True)     # inside a labelled hypothetical split only
    issues = split_problems(unit_text, split_dict)   # labels and arithmetic of a hypothetical split

The footer, disclaimer and labels below are the canonical hard-coded strings. Templates must carry them word
for word (tests/test_anjali_compliance.py), and they are rendered by code, never by a model.
"""
import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
AMC_YAML = ROOT / "compliance" / "amc_names.yaml"
AMC_AMFI = ROOT / "compliance" / "amc_names_amfi.txt"

FOOTER = "ARN-366802 | AMFI-registered Mutual Fund Distributor | www.assetplus.in/mfd/ARN-366802"
DISCLAIMER = "Mutual Fund investments are subject to market risks, read all scheme related documents carefully"
SPLIT_LABEL = "Hypothetical category split, not any fund or recommendation"
ILLUSTRATION_NOTE = "For illustration only"

FUND_WORDS = r"(?:mutual funds?|funds?|schemes?|mf|amcs?|asset management|nfos?|units?|portfolios?|sips?|folios?|elss)"
CATEGORY_WORDS = (r"(?:flexi|large|mid|small|multi|index|liquid|bluechip|blue chip|value|focused|hybrid|debt|"
                  r"equity|gold|tax saver|elss|balanced|arbitrage|overnight|gilt|contra|dividend)")

# Words that, in the same sentence as a fund word, make a buy/sell/pick/recommendation call.
CALL_VERBS = re.compile(r"\b(buy|buys|buying|bought|sell|sells|selling|sold|pick|picks|picking|picked|"
                        r"recommend\w*|suggest(?:ed|s)? (?:this|that|a|the) (?:fund|scheme))\b", re.IGNORECASE)
FUND_IN_SENTENCE = re.compile(rf"\b{FUND_WORDS}\b", re.IGNORECASE)
RANKING = re.compile(rf"\b(best|top|top[- ]rated|top[- ]performing|highest[- ]rated|number one|no\.? ?1|#1|winning|"
                     rf"star|favourite|favorite)\b\W+(?:[\w-]+\W+){{0,3}}?{FUND_WORDS}\b", re.IGNORECASE)
# Phrases that name a recommendation only to deny it (the split label itself).
NEGATED = re.compile(r"\bnot (?:any fund or |a |an )?(?:recommendation|advice)\b|\bno recommendations?\b",
                     re.IGNORECASE)

RETURNS = re.compile(
    r"\b(returns?|returned|cagr|xirr|irr|past performance|track record|outperform\w*|underperform\w*|"
    r"annuali[sz]ed|yield(?:s|ed)?|beat(?:s|ing)? (?:the )?(?:index|benchmark|market|fds?|inflation)|"
    r"compound(?:s|ed)? (?:to|into))\b", re.IGNORECASE)
PROJECTION = re.compile(
    r"\b(?:will|could|can|may|might|would)\s+(?:grow|become|turn into|be worth|reach|double|triple|multiply)\b"
    r"[^.\n]{0,40}?(?:\brs\b\.?|\u20b9|lakh|crore|\d)"
    r"|\b(?:worth|corpus|maturity value|future value|grows? to|grew to|grown to)\b[^.\n]{0,30}?(?:\brs\b\.?|\u20b9|lakh|crore|\d)"
    r"|\b(?:grew|grown|growth|gain(?:s|ed)?|profit|earn(?:s|ed|ings)?)\b[^.\n]{0,30}?\d"
    r"|\d[\d,.]*\s*(?:x|times)\s+(?:your money|growth|returns?)",
    re.IGNORECASE)
PERCENT = re.compile(r"\d\s*(?:%|percent\b|per cent\b)", re.IGNORECASE)


@lru_cache(maxsize=4)
def _amc_patterns(yaml_path=str(AMC_YAML), amfi_path=str(AMC_AMFI)):
    d = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8"))
    always = list(d.get("always") or [])
    p = Path(amfi_path)
    if p.exists():
        always += [n.strip() for n in p.read_text(encoding="utf-8").splitlines() if n.strip()]
    edge = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"
    pats = [(n, re.compile(edge[0] + re.escape(n).replace(r"\ ", r"\s+") + edge[1], re.IGNORECASE)) for n in always]
    for n in d.get("with_fund_context") or []:
        pats.append((n, re.compile(edge[0] + re.escape(n).replace(r"\ ", r"\s+") + edge[1]
                                   + rf"\W+(?:[\w-]+\W+){{0,2}}?(?:{FUND_WORDS}|{CATEGORY_WORDS}\s+funds?)\b",
                                   re.IGNORECASE)))
    return pats


HASHTAG_FUND_TAIL = ("mutualfund", "mf", "amc", "fund", "sip", "scheme", "assetmanagement")


def _hashtag_brands(text):
    """Brands at the start of a hashtag: #HDFCMutualFund, #hdfcmf, #ParagParikh (not #Navigate, #Routine)."""
    found = set()
    for n, _ in _amc_patterns():
        compact = re.sub(r"[^a-z0-9]", "", n.lower())
        if not compact:
            continue
        for tag in re.findall(r"#(\w+)", text):
            if not tag.lower().startswith(compact):
                continue
            rest = tag[len(compact):]
            if not rest or not rest[0].islower() or rest.lower().startswith(HASHTAG_FUND_TAIL):
                found.add(n)
    return found


def amc_names_in(text):
    """AMC or scheme brand names found in text, hashtags included."""
    return sorted({n for n, rx in _amc_patterns() if rx.search(text)} | _hashtag_brands(text))


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def lint_text(text, allow_percent=False):
    """Fund-rule violations in one piece of viewer-facing text. Empty list = clean."""
    issues = [f"names an AMC or scheme: {n}" for n in amc_names_in(text)]
    clean = NEGATED.sub(" ", text.replace(SPLIT_LABEL, " "))
    for s in sentences(clean):
        v = CALL_VERBS.search(s)
        if v and FUND_IN_SENTENCE.search(s):
            issues.append(f"'{v.group(0)}' in a fund context: {s.strip()[:80]!r}")
    m = RANKING.search(clean)
    if m:
        issues.append(f"ranks funds: {m.group(0)!r}")
    m = RETURNS.search(clean)
    if m:
        issues.append(f"returns or performance language: {m.group(0)!r}")
    m = PROJECTION.search(clean)
    if m:
        issues.append(f"growth projection: {m.group(0)!r}")
    if not allow_percent and PERCENT.search(clean):
        issues.append("percentage outside a labelled hypothetical split")
    return issues


def has_label(text, label):
    return label.lower() in text.lower()


def split_problems(text, split):
    """A hypothetical split must carry both labels and add up to 100."""
    probs = []
    if not has_label(text, SPLIT_LABEL):
        probs.append(f"hypothetical split without the label {SPLIT_LABEL!r}")
    if not has_label(text, ILLUSTRATION_NOTE):
        probs.append(f"hypothetical split without {ILLUSTRATION_NOTE!r}")
    if split is not None:
        try:
            if sum(float(v) for v in split.values()) != 100:
                probs.append("hypothetical split does not add up to 100")
        except (TypeError, ValueError, AttributeError):
            probs.append("hypothetical split is not a {category: share} map")
    return probs
