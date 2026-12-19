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

try:
    import yaml
except ImportError:   # the frozen compliance-guard workflow installs only requests, anthropic and pytest
    yaml = None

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

# A buy/sell/pick/recommend call acting on a fund: the verb within three words before a fund word, or a fund
# word within three words before the verb ("which fund to buy"). SIP schedule words (a SIP date, day, amount)
# are not a fund, so "Pick a SIP date" is fine.
CALL_VERB = (r"(?:buy|buys|buying|bought|sell|sells|selling|sold|pick|picks|picking|picked|recommend\w*|"
             r"suggest(?:s|ed)?|switch(?:es|ed)? (?:to|into))")
FUND_OBJECT = r"(?:mutual funds?|funds?|schemes?|mf|amcs?|nfos?|units?|portfolios?|sips?|elss)"
SIP_SCHEDULE = re.compile(r"\bsips? (?:date|day|amount|mandate|habit|reminder|instal+ment)s?\b", re.IGNORECASE)
CALL = re.compile(rf"\b{CALL_VERB}\b\W+(?:[\w'-]+\W+){{0,3}}?{FUND_OBJECT}\b"
                  rf"|\b{FUND_OBJECT}\b\W+(?:[\w'-]+\W+){{0,3}}?{CALL_VERB}\b", re.IGNORECASE)
RANKING = re.compile(rf"\b(best|top|top[- ]rated|top[- ]performing|highest[- ]rated|number one|no\.? ?1|#1|winning|"
                     rf"star|favourite|favorite)\b\W+(?:[\w-]+\W+){{0,3}}?{FUND_WORDS}\b", re.IGNORECASE)
# Phrases that name a recommendation only to deny it (the split label itself).
NEGATED = re.compile(r"\bnot (?:any fund or |a |an )?(?:recommendation|advice)\b|\bno recommendations?\b"
                     r"|\bnot (?:a |any )?returns?\b",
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
def _simple_lists(text):
    """Parser for the flat `key:` + `- item` layout of compliance/amc_names.yaml, used when PyYAML is absent."""
    out, key = {}, None
    for raw in text.splitlines():
        line = raw.split(" #")[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        if not line.startswith((" ", "-")) and line.endswith(":"):
            key = line[:-1].strip()
            out[key] = []
        elif line.strip().startswith("- ") and key:
            out[key].append(line.strip()[2:].strip().strip("'\""))
        else:
            raise ValueError(f"unexpected line in AMC list: {raw!r}")
    return out


def _amc_patterns(yaml_path=str(AMC_YAML), amfi_path=str(AMC_AMFI)):
    text = Path(yaml_path).read_text(encoding="utf-8")
    d = yaml.safe_load(text) if yaml else _simple_lists(text)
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
    for s in sentences(SIP_SCHEDULE.sub("schedule", clean)):
        v = CALL.search(s)
        if v:
            issues.append(f"fund call ({v.group(0)!r}): {s.strip()[:80]!r}")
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


# ---------------------------------------------------------------- content rules beyond funds (v3 + Anjali addendum)
SOCIAL_PROOF_NUMBER = re.compile(
    r"\b\d[\d,.]*\s*(?:\+|k|lakh|crore|thousand|million)?\+?\s+(?:happy |satisfied |chennai |indian |tamil |local )?"
    r"(?:families|investors|people|clients|customers|members|followers|parents|women|users|subscribers|households)\b"
    r"|\b(?:thousands|lakhs|millions|hundreds|crores|100s|1000s) of\s+(?:\w+\s+)?"
    r"(?:families|investors|people|clients|customers|users|households|parents|women)\b",
    re.IGNORECASE)
TESTIMONIAL = re.compile(
    r"\b(?:real|actual|true) (?:customer|client|investor|story|stories)\b|\bour (?:clients?|customers?|investors?)\b"
    r"|\btestimonials?\b|\banjali (?:invested|earned|made|gained|bought|chose|picked)\b"
    r"|\b(?:i|she|he|we) (?:invested|earned|gained|made) (?:in|rs|\u20b9|\d)",
    re.IGNORECASE)
RETENTION_CURVE = re.compile(r"retention[\s_-]*curve", re.IGNORECASE)
TAX = re.compile(r"\b(?:tax|taxes|taxed|taxation|elss|80\s?c|ltcg|stcg|capital gains?|tds|itr|indexation|"
                 r"tax[- ]sav(?:er|ing))\b", re.IGNORECASE)
SCARCITY = re.compile(
    r"\b(?:limited|only \d+|few (?:seats|spots|slots|places)|last (?:chance|few|day)|closing soon|"
    r"ends? (?:soon|today|tonight|this week)|(?:spots?|seats?|slots?) left|while (?:seats|spots) last|"
    r"first \d+|book (?:now|today)|register (?:now|today)|(?:this (?:week|month)|today) only)\b",
    re.IGNORECASE)
SCARCITY_OK = re.compile(r"\b(?:onboarding|webinar)\b", re.IGNORECASE)


def content_issues(text):
    """Rules from the Anjali addendum that are not about funds: social-proof numbers, testimonials, the
    retention curve as copy, tax content (not allowed until the owner reviews it), and scarcity that does not
    name onboarding or a webinar."""
    issues = []
    m = SOCIAL_PROOF_NUMBER.search(text)
    if m:
        issues.append(f"social-proof number: {m.group(0)!r}")
    m = TESTIMONIAL.search(text)
    if m:
        issues.append(f"testimonial or customer claim: {m.group(0)!r}")
    if RETENTION_CURVE.search(text):
        issues.append("'retention curve' used as on-screen copy (it is an analytics measure)")
    m = TAX.search(text)
    if m:
        issues.append(f"tax content is on hold for owner review: {m.group(0)!r}")
    for s in sentences(text):
        m = SCARCITY.search(s)
        if m and not SCARCITY_OK.search(s):
            issues.append(f"scarcity line does not name onboarding or a webinar: {s.strip()[:80]!r}")
    return issues


def lint_all(text, allow_percent=False):
    """Fund rules + addendum content rules for one piece of viewer-facing text."""
    return lint_text(text, allow_percent=allow_percent) + content_issues(text)
