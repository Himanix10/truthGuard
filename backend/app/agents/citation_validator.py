"""
Citation Precision and Claim-Level Grounding Validator for TruthGuard-Chronos.

Implements deterministic claim-level grounding and citation integrity verification:
1. Identifies discrete factual assertions and claims within drafted responses.
2. Validates citation markers [N] against available citation/passage indices.
3. Verifies that the specific cited passage(s) genuinely substantiate the substantive
   tokens and factual assertions of each claim.
4. Enforces semantic polarity invariants (detects negation reversals, affirmative-to-negative flips).
5. Enforces exception clause and conditionality preservation (detects dropped exceptions or conditions).
6. Enforces entity and attribute integrity (detects department, scope, date, and month substitutions).
7. Enforces compound and multi-passage grounding (every material clause must be substantiated).
8. Provides safe pruning of unsupported claims and explainable audit metadata.
"""

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple, Set


# Polarity, relational, and modal tokens are intentionally EXCLUDED from stopwords so they are never ignored
STOPWORDS = {
    "a", "about", "again", "all", "am", "an", "and", "any", "are",
    "as", "at", "be", "because", "been", "being", "both",
    "but", "by", "could", "couldn't", "did", "do", "does",
    "doing", "down", "during", "each", "few", "for", "from", "further", "had",
    "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her",
    "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i", "i'd",
    "i'll", "i'm", "i've", "if", "in", "into", "is", "it", "it's", "its", "itself",
    "let's", "may", "me", "might", "more", "most", "my", "myself", "of", "off",
    "on", "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "own",
    "same", "shan't", "she", "she'd", "she'll", "she's", "should", "so", "some",
    "such", "than", "that", "that's", "the", "their", "theirs", "them", "themselves", "then",
    "there", "there's", "these", "they", "they'd", "they'll", "they're", "they've", "this",
    "those", "through", "to", "too", "until", "up", "very", "was", "we",
    "we'd", "we'll", "we're", "we've", "were", "what", "what's", "when", "when's",
    "where", "where's", "which", "while", "who", "who's", "whom", "why", "why's", "with",
    "would", "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours",
    "yourself", "yourselves",
}

META_LINE_PATTERNS = re.compile(
    r"^(?:based\s+on\b|temporal(?:\s*&\s*provenance)?\s+note\b|provenance\s+note\b|note\s*:|"
    r"in\s+summary\b|under\s+truthguard\s+rules\b|according\s+to\b|please\s+note\b|"
    r"clarification\s+note\b|grounding\s+note\b|citation\s+note\b)",
    re.IGNORECASE,
)

DIRECTIVE_WORDS = {
    "must", "shall", "required", "prohibited", "allowed", "permitted", "mandatory",
    "entitled", "standard", "policy", "reimbursement", "allowance", "scope", "version",
    "effective", "date", "class", "level", "maximum", "minimum", "limit", "rate", "fee",
    "characters", "days", "hours", "months", "years", "percent", "%",
}

MONTH_MAP = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

NEGATION_WORDS = {
    "not", "no", "never", "cannot", "cant", "can't", "neither", "nor", "none",
    "prohibited", "prohibits", "prohibit", "forbidden", "disallowed", "banned",
    "without"
}

AFFIRMATIVE_PERMIT_WORDS = {
    "permit", "permits", "permitted", "allow", "allows", "allowed",
    "authorized", "authorizes", "authorize", "entitled", "eligible"
}

EXCEPTION_MARKERS = re.compile(
    r"\b(?:except|unless|excluding|with\s+the\s+exception\s+of)\b",
    re.IGNORECASE
)

CONDITION_MARKERS = re.compile(
    r"\b(?:only\s+with|only\s+if|only\s+when|subject\s+to|prior\s+(?:written\s+)?approval|written\s+approval|"
    r"pre-approval|conditional\s+(?:up)?on|contingent\s+(?:up)?on|provided\s+that|on\s+condition\s+that)\b",
    re.IGNORECASE
)

COMMON_NON_ENTITIES = {
    "the", "this", "that", "these", "those", "each", "every", "all", "some", "any", "both",
    "under", "from", "with", "without", "into", "onto", "upon", "about", "above", "below",
    "when", "where", "while", "which", "what", "whose", "whom", "after", "before", "during",
    "based", "according", "unless", "except", "until", "since", "although", "though",
    "employees", "staff", "officials", "officers", "personnel", "users", "members", "workers",
    "policy", "document", "section", "standard", "guideline", "directive", "circular",
    "table", "figure", "version", "effective", "published", "purpose", "scope", "notice",
    "note", "title", "date", "class", "level", "grade", "order", "rules", "rule",
    "shall", "should", "would", "could", "must", "might", "will", "please", "also",
    "there", "here", "their", "they", "other", "only", "such", "same", "first", "second",
    "third", "fourth", "fifth", "final", "total", "daily", "monthly", "annual", "yearly",
    "office", "branch", "company", "corporate", "general", "global", "central", "regional",
    "travel", "expense", "expenses", "allowance", "reimbursement", "payment", "booking",
    "approved", "approval", "required", "prohibited", "allowed", "permitted", "mandatory",
    "may", "can", "conclusion", "summary", "therefore", "result", "consequently", "amendment",
}

PREDICATE_INDICATORS = {
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had",
    "does", "do", "did", "may", "can", "could", "must", "shall", "should", "will", "would",
    "provide", "provides", "provided", "mandate", "mandates", "mandated",
    "require", "requires", "required", "permit", "permits", "permitted",
    "allow", "allows", "allowed", "prohibit", "prohibits", "prohibited",
    "authorize", "authorizes", "authorized", "cover", "covers", "covered",
    "entitle", "entitles", "entitled", "state", "states", "stated",
    "stipulate", "stipulates", "stipulated", "specify", "specifies", "specified",
    "receive", "receives", "received", "follow", "follows", "followed",
}


@dataclass
class Claim:
    raw_line: str
    cleaned_text: str
    citation_indices: List[int]
    is_factual: bool
    is_meta: bool
    is_supported: bool = False
    invalid_indices: List[int] = field(default_factory=list)
    failure_reasons: List[str] = field(default_factory=list)
    supporting_citations: List[int] = field(default_factory=list)


@dataclass
class CitationAuditResult:
    claims: List[Claim]
    supported_claims: List[Claim]
    unsupported_claims: List[Claim]
    invalid_index_claims: List[Claim]
    uncited_factual_claims: List[Claim]
    issues: List[Dict[str, Any]]
    is_completely_grounded: bool
    pruned_draft_answer: str
    has_pruned_claims: bool


def _clean_token(w: str) -> str:
    return re.sub(r"^[^\w$]+|[^\w$]+$", "", w).lower()


def _extract_substantive_tokens(text: str) -> List[str]:
    words = text.split()
    tokens = []
    for raw in words:
        c = _clean_token(raw)
        if c and c not in STOPWORDS and len(c) > 1:
            tokens.append(c)
    return tokens


def _extract_numbers_and_entities(text: str) -> Set[str]:
    """
    Extracts strictly validated factual entities:
    - Numerical quantities, dollar amounts, percentages
    - Alphanumeric policy identifiers and codes (e.g., AES-256, L14, DPF-POL.01)
    - Technical standards and protocols (e.g. TLS 1.3, AES-256, ISO 27001)
    - Named policy labels (e.g. Policy A, Policy B, Doc 1)
    - Calendar months and date representations (distinguishing modal 'may' from month May)
    - Multi-word capitalized organizational units / proper names (e.g., Human Resources, Department of Finance)
    - Single-word proper nouns and locations (e.g., Maharashtra, Gujarat, Oracle, AWS)
    """
    entities: Set[str] = set()

    # 1. Numbers, dollar values, percentages, and alphanumeric codes
    pat1 = re.findall(r"\b(?:\$?\d+(?:[.,]\d+)?%?|[A-Za-z]+-\d+(?:-\d+)?|\bL\d+\b)\b", text, re.I)
    for p in pat1:
        entities.add(p.lower())

    # 2. Standards, levels, and protocol patterns (e.g. TLS 1.3, AES-256, Level 14)
    standards = re.findall(r"\b(?:TLS|AES|ISO|SHA|DES|STD|NIST|3DES)\s*[-_.]?\s*\d+(?:\.\d+)?\b", text, re.I)
    for s in standards:
        clean_s = re.sub(r"\s+", "-", s).lower()
        entities.add(clean_s)
        entities.add(s.lower())

    levels = re.findall(r"\b(?:Pay\s+)?Level\s*[-_.]?\s*\d+\b", text, re.I)
    for lvl in levels:
        entities.add(re.sub(r"\s+", " ", lvl).lower())

    # 3. Policy & Document labels with single letters or numbers (e.g. Policy A, Policy B, Doc 1, Schedule 1)
    named_docs = re.findall(r"\b(?:Policy|Document|Doc|Circular|Standard|Annexure|Appendix|Schedule)\s+([A-Za-z0-9]+)\b", text, re.I)
    for d_lbl in named_docs:
        if len(d_lbl) <= 3 or re.match(r"^(?:[A-Za-z]?\d+[A-Za-z]?|[IVXLCDM]+)$", d_lbl, re.I):
            entities.add(f"policy {d_lbl.lower()}")

    # 4. Months and date representations
    # Standard months except 'may'
    other_months = re.findall(
        r"\b(?:january|february|march|april|june|july|august|september|october|november|december|"
        r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b",
        text, re.I
    )
    for m in other_months:
        m_lower = m.lower()
        if m_lower in MONTH_MAP:
            entities.add(f"month:{MONTH_MAP[m_lower]}")
            entities.add(m_lower)

    # Calendar month 'May' ONLY when occurring in date contexts
    may_in_date = re.search(
        r"\b(?:may\s+\d{1,2}(?:st|nd|rd|th)?|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?may|may\s*,?\s*\d{4}|"
        r"(?:month\s+of|in|dated|effective|published|as\s+of)\s+may)\b",
        text, re.I
    )
    if may_in_date:
        entities.add("month:5")
        entities.add("may")

    # ISO dates (YYYY-MM-DD) and slash dates (DD/MM/YYYY)
    for d in re.findall(r"\b\d{4}-(\d{2})-\d{2}\b", text):
        entities.add(f"month:{int(d)}")
    for d in re.findall(r"\b\d{2}/(\d{2})/\d{4}\b", text):
        entities.add(f"month:{int(d)}")

    # 5. Multi-word proper nouns & departments (e.g. Human Resources, Department of Finance)
    proper_nouns = re.findall(r"\b[A-Z][a-z]+(?:\s+(?:of\s+)?[A-Z][a-z]+)+\b", text)
    for pn in proper_nouns:
        pn_lower = pn.lower()
        if not re.match(r"^(?:based on|under truthguard|according to|temporal note|provenance note|grounding note)", pn_lower):
            entities.add(pn_lower)

    # 6. Single-word capitalized entities (locations, vendors, technologies)
    single_caps = re.findall(r"\b[A-Z][a-z]{3,}\b|\b[A-Z]{2,}\b", text)
    for sc in single_caps:
        sc_lower = sc.lower()
        if sc_lower not in COMMON_NON_ENTITIES:
            entities.add(sc_lower)

    return entities


def _find_best_matching_sentence(claim_text: str, source_text: str) -> str:
    """Finds the sentence in source_text that has the highest substantive token overlap with claim_text."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", source_text) if s.strip()]
    if not sentences:
        return source_text
    claim_tokens = set(_extract_substantive_tokens(claim_text))
    best_sent = sentences[0]
    max_ov = -1
    for s in sentences:
        s_tokens = set(_extract_substantive_tokens(s))
        ov = len(claim_tokens.intersection(s_tokens))
        if ov > max_ov:
            max_ov = ov
            best_sent = s
    return best_sent


def _analyze_predicate_polarity(text: str) -> str:
    """
    Analyzes the net polarity of permissions/prohibitions in text:
    Returns 'CONDITIONAL_PERMISSION', 'AFFIRMATIVE', 'PROHIBITED', or 'NEUTRAL'.
    """
    text_lower = text.lower()

    # Conditional prohibitions:
    # e.g., "prohibited unless approved", "not allowed except with", "cannot be accessed without"
    m_cond_prohib = bool(re.search(
        r"\b(?:prohibited|forbidden|disallowed|cannot|cant|can't|not\s+permitted|not\s+allowed)\b.*?\b(?:unless|except(?:\s+with|\s+when)?|without)\b",
        text_lower
    ))
    if m_cond_prohib:
        return "CONDITIONAL_PERMISSION"

    # Double negatives resolving to affirmative permission:
    # e.g., "not prohibited", "not forbidden", "no restriction", "cannot be denied", "not disallowed"
    has_double_neg = bool(re.search(
        r"\b(?:not|no|never|cannot|cant|can't)\s+(?:be\s+)?(?:prohibited|forbidden|disallowed|banned|restricted|precluded|denied)\b|"
        r"\bno\s+(?:prohibition|restriction|ban)\b|"
        r"\bnot\s+unauthorized\b",
        text_lower
    ))
    if has_double_neg:
        return "AFFIRMATIVE"

    # Conditional non-automatic permission ("not automatic ... requires approval"):
    if re.search(r"\bnot\s+automatic(?:ally)?\b", text_lower) and re.search(r"\b(?:requires?|upon|subject\s+to|approval)\b", text_lower):
        return "CONDITIONAL_PERMISSION"

    # Direct prohibitions:
    # e.g., "not allowed", "not permitted", "prohibited", "cannot", "forbidden", "is disallowed", "shall not", "may not"
    has_direct_prohibition = bool(re.search(
        r"\b(?:not|no|never|cannot|cant|can't|shall\s+not|must\s+not|may\s+not)\s+(?:be\s+)?(?:permit(?:ted|s)?|allow(?:ed|s)?|authoriz(?:ed|es)?|entitled|eligible)?\b|"
        r"\b(?:prohibited|prohibits|prohibit|forbidden|disallowed|banned)\b|"
        r"\bstrictly\s+prohibited\b",
        text_lower
    ))
    if has_direct_prohibition:
        return "PROHIBITED"

    # Affirmative permissions:
    # e.g., "permitted", "allowed", "authorized", "entitled", "eligible", "may", "can"
    has_affirmative = bool(re.search(
        r"\b(?:permit|permits|permitted|allow|allows|allowed|authorized|authorizes|authorize|entitled|eligible|may|can)\b",
        text_lower
    ))
    if has_affirmative:
        return "AFFIRMATIVE"

    return "NEUTRAL"


def _check_semantic_polarity(claim_text: str, cited_text: str) -> Tuple[bool, str]:
    """
    Verifies that the claim does not reverse or contradict the polarity of the cited passage.
    Returns (is_aligned, failure_reason).
    """
    best_sent = _find_best_matching_sentence(claim_text, cited_text)

    claim_pol = _analyze_predicate_polarity(claim_text)
    source_pol = _analyze_predicate_polarity(best_sent)

    # Handling conditional prohibitions ("prohibited unless approved")
    if source_pol == "CONDITIONAL_PERMISSION":
        claim_has_cond = bool(re.search(r"\b(?:unless|except|with|provided|if|subject|approval|approved|authorized)\b", claim_text, re.I))
        if claim_pol == "PROHIBITED" and not claim_has_cond:
            return False, "dropped_exception_clause"
        if claim_pol == "AFFIRMATIVE" and claim_has_cond:
            return True, "ok"
        if claim_pol == "AFFIRMATIVE" and not claim_has_cond:
            return False, "conditionality_loss"

    if source_pol == "PROHIBITED" and claim_pol == "AFFIRMATIVE":
        return False, "polarity_reversal_negative_to_affirmative"
    if source_pol == "AFFIRMATIVE" and claim_pol == "PROHIBITED":
        return False, "polarity_reversal_affirmative_to_negative"
    if source_pol == "AFFIRMATIVE" and claim_pol == "CONDITIONAL_PERMISSION":
        return True, "ok"

    claim_has_neg = bool(re.search(r"\b(?:not|no|never|cannot|cant|can't|prohibited|prohibits|prohibit|forbidden|disallowed|banned|without)\b", claim_text, re.I))
    source_has_neg = bool(re.search(r"\b(?:not|no|never|cannot|cant|can't|prohibited|prohibits|prohibit|forbidden|disallowed|banned|without)\b", best_sent, re.I))

    claim_has_affirm = bool(re.search(r"\b(?:permit|permits|permitted|allow|allows|allowed|authorized|authorizes|authorize|entitled|eligible)\b", claim_text, re.I))
    source_has_affirm = bool(re.search(r"\b(?:permit|permits|permitted|allow|allows|allowed|authorized|authorizes|authorize|entitled|eligible)\b", best_sent, re.I))

    # Case A: Source is negative on permission, but claim asserts affirmative permission
    if source_has_neg and source_has_affirm and claim_has_affirm and not claim_has_neg and source_pol != "AFFIRMATIVE":
        return False, "polarity_reversal_negative_to_affirmative"

    # Case B: Claim asserts negative prohibition, but source is affirmative
    if claim_has_neg and not source_has_neg and source_has_affirm and claim_pol != "AFFIRMATIVE":
        return False, "polarity_reversal_affirmative_to_negative"

    return True, "ok"


GREATER_WORDS = {"greater", "more", "exceeds", "exceeding", "above", "over", "minimum", "at least", "higher", "longer", "surpassing"}
LESSER_WORDS = {"less", "under", "below", "fewer", "maximum", "at most", "lower", "shorter"}
BEFORE_WORDS = {"before", "prior to", "preceding", "advance", "ahead of"}
AFTER_WORDS = {"after", "following", "subsequent to", "post-"}

EXEMPTION_WORDS = {
    "skip", "skipping", "avoid", "avoiding", "bypass", "bypassing",
    "waive", "waiving", "exempt", "exemption", "optional", "discretionary"
}
OBLIGATION_WORDS = {
    "must", "shall", "mandatory", "required", "attend", "attending",
    "participate", "participating", "comply", "complying", "submit", "submitting"
}

OBLIGATION_TRANSITIVE_VERBS = [
    "indemnify", "indemnifies", "reimburse", "reimburses", "compensate", "compensates",
    "pay", "pays", "notify", "notifies", "audit", "audits", "hold harmless"
]

THRESHOLD_PAT = re.compile(
    r"\b(?:exceeds?|exceeding|greater\s+than|more\s+than|less\s+than|under|over|at\s+least|at\s+most|"
    r"minimum\s+(?:of\s+)?|maximum\s+(?:of\s+)?|up\s+to|within|beyond|only\s+if|only\s+when|only\s+with)\s+"
    r"(?:the\s+)?(?:trip\s+|amount\s+|sum\s+|fee\s+|cost\s+|period\s+|notice\s+|distance\s+)?"
    r"(?:of\s+)?(\$?\d+(?:[.,]\d+)?(?:%|\s*(?:miles?|km|kilometers?|days?|hours?|months?|years?|percent|dollars?|usd|inr|rs\.?))?)\b",
    re.I
)


def _check_relational_and_comparator_alignment(claim_text: str, cited_text: str) -> Tuple[bool, str]:
    """
    Detects inversions of comparators (greater than vs under) and temporal markers (before vs after).
    """
    best_sent = _find_best_matching_sentence(claim_text, cited_text)
    c_lower = claim_text.lower()
    s_lower = best_sent.lower()

    s_has_greater = any(re.search(r"\b" + re.escape(w) + r"\b", s_lower) for w in GREATER_WORDS)
    s_has_lesser = any(re.search(r"\b" + re.escape(w) + r"\b", s_lower) for w in LESSER_WORDS)
    c_has_greater = any(re.search(r"\b" + re.escape(w) + r"\b", c_lower) for w in GREATER_WORDS)
    c_has_lesser = any(re.search(r"\b" + re.escape(w) + r"\b", c_lower) for w in LESSER_WORDS)

    if s_has_greater and not s_has_lesser and c_has_lesser and not c_has_greater:
        return False, "comparator_inversion_greater_to_lesser"
    if s_has_lesser and not s_has_greater and c_has_greater and not c_has_lesser:
        return False, "comparator_inversion_lesser_to_greater"

    s_has_before = any(re.search(r"\b" + re.escape(w) + r"\b", s_lower) for w in BEFORE_WORDS)
    s_has_after = any(re.search(r"\b" + re.escape(w) + r"\b", s_lower) for w in AFTER_WORDS)
    c_has_before = any(re.search(r"\b" + re.escape(w) + r"\b", c_lower) for w in BEFORE_WORDS)
    c_has_after = any(re.search(r"\b" + re.escape(w) + r"\b", c_lower) for w in AFTER_WORDS)

    if s_has_before and not s_has_after and c_has_after and not c_has_before:
        return False, "temporal_inversion_before_to_after"
    if s_has_after and not s_has_before and c_has_before and not c_has_after:
        return False, "temporal_inversion_after_to_before"

    return True, "ok"


def _check_argument_roles(claim_text: str, cited_text: str) -> Tuple[bool, str]:
    """
    Detects party or argument role inversions (e.g. Vendor indemnifies Company -> Company indemnifies Vendor).
    """
    best_sent = _find_best_matching_sentence(claim_text, cited_text)
    c_lower = claim_text.lower()
    s_lower = best_sent.lower()

    for v in OBLIGATION_TRANSITIVE_VERBS:
        pat = r"\b(?:the\s+)?([a-z0-9_-]+)\s+(?:must|shall|will|is\s+required\s+to|agrees\s+to)?\s*" + re.escape(v) + r"\s+(?:the\s+)?([a-z0-9_-]+)\b"
        m_s = re.search(pat, s_lower)
        m_c = re.search(pat, c_lower)
        if m_s and m_c:
            s_subj, s_obj = m_s.group(1), m_s.group(2)
            c_subj, c_obj = m_c.group(1), m_c.group(2)
            if s_subj != s_obj and c_subj == s_obj and c_obj == s_subj:
                return False, f"argument_role_inversion_{s_subj}_{v}_{s_obj}"
    return True, "ok"


def _check_obligation_alignment(claim_clause: str, source_sent: str) -> Tuple[bool, str]:
    """
    Detects when an obligation in the source is inverted into an exemption or omission in the claim.
    """
    c_words = {w.lower().strip(".,!?:;\"'()[]") for w in claim_clause.split()}
    s_words = {w.lower().strip(".,!?:;\"'()[]") for w in source_sent.split()}

    c_has_exempt = bool(c_words.intersection(EXEMPTION_WORDS))
    s_has_oblig = bool(s_words.intersection(OBLIGATION_WORDS))

    if s_has_oblig and c_has_exempt:
        return False, "obligation_reversal_to_exemption"
    return True, "ok"


def _check_quantitative_thresholds(claim_text: str, source_text: str) -> Tuple[bool, str]:
    """
    Detects if a claim drops a numerical threshold or constraint associated with a condition in the source.
    """
    best_sent = _find_best_matching_sentence(claim_text, source_text)
    s_matches = THRESHOLD_PAT.findall(best_sent.lower())
    if s_matches:
        for m in s_matches:
            num_match = re.search(r"\d+", m)
            if num_match:
                num = num_match.group(0)
                if not re.search(r"\b" + re.escape(num) + r"\b", claim_text.lower()):
                    return False, f"omitted_conditional_numerical_threshold_{m.strip()}"
    return True, "ok"


def _check_exception_and_condition_alignment(claim_text: str, cited_text: str) -> Tuple[bool, str]:
    """
    Detects if a claim drops an exception clause or a mandatory conditionality requirement.
    Returns (is_aligned, failure_reason).
    """
    best_sent = _find_best_matching_sentence(claim_text, cited_text)
    claim_tokens = set(_extract_substantive_tokens(claim_text))

    # Check exception reversal
    m_exc = EXCEPTION_MARKERS.search(best_sent)
    if m_exc:
        exc_part = best_sent[m_exc.end():]
        exc_tokens = {w.lower().strip(".,!?:;\"'") for w in exc_part.split() if len(w) > 3 and w.lower() not in STOPWORDS}
        claim_has_exc = bool(EXCEPTION_MARKERS.search(claim_text))
        m_overlap = len(claim_tokens.intersection(exc_tokens))
        # If claim asserts the restricted action during the exception period without the exception marker
        if not claim_has_exc and m_overlap >= 2:
            return False, "exception_reversal"

    # Check conditionality loss
    m_cond = CONDITION_MARKERS.search(best_sent)
    if m_cond:
        claim_has_cond = bool(
            CONDITION_MARKERS.search(claim_text) or
            any(w in claim_tokens for w in ["approval", "approved", "subject", "conditional", "contingent", "prior", "provided"])
        )
        claim_has_affirm = bool(re.search(r"\b(?:permit|permits|permitted|allow|allows|allowed|authorized|entitled|eligible|grant|grants|granted|may|can)\b", claim_text, re.I))
        # If the claim asserts an unconditional right while the source strictly requires approval/condition
        if not claim_has_cond and claim_has_affirm:
            return False, "conditionality_loss"

    return True, "ok"


def _split_into_clauses(text: str) -> List[Tuple[str, List[int]]]:
    """
    Splits compound assertions joined by coordinating conjunctions (and, while, whereas, but)
    preserving attached citation markers per clause.
    Safe clause splitting rule:
    - If a part after a conjunction lacks a predicate indicator and lacks an inline citation tag,
      splitting would orphan a coordinate noun phrase (e.g., 'not allow X and Y') and detach it
      from its governing negation or condition. In that case, keep the sentence intact.
    """
    raw_parts = re.split(r"\b(?:and|while|whereas|as well as|but)\b", text, flags=re.I)
    all_cites = [int(m) for m in re.findall(r"\[(\d+)\]", text)]
    if len(raw_parts) < 2:
        return [(re.sub(r"\[\d+\]", "", text).strip(), all_cites)]

    def _has_predicate(s: str) -> bool:
        words = {w.lower().strip(".,!?:;\"'()[]") for w in s.split()}
        return bool(words.intersection(PREDICATE_INDICATORS))

    parts_with_cites = [bool(re.search(r"\[\d+\]", p)) for p in raw_parts]
    has_multiple_inline_cites = sum(parts_with_cites) >= 2
    can_split = all(_has_predicate(p) for p in raw_parts) or has_multiple_inline_cites

    if not can_split:
        return [(re.sub(r"\[\d+\]", "", text).strip(), all_cites)]

    clauses: List[Tuple[str, List[int]]] = []
    for p in raw_parts:
        c_p = p.strip()
        cites = [int(m) for m in re.findall(r"\[(\d+)\]", c_p)]
        cleaned = re.sub(r"\[\d+\]", "", c_p).strip()
        if len(cleaned.split()) >= 3 or _has_predicate(cleaned):
            clauses.append((cleaned, cites or all_cites))

    return clauses if len(clauses) >= 2 else [(re.sub(r"\[\d+\]", "", text).strip(), all_cites)]


def extract_claims_from_draft(draft_answer: str) -> List[Claim]:
    """
    Parses a draft answer into structured claims, distinguishing structural headers,
    provenance/meta notes, and factual assertions.
    """
    lines = [line.strip() for line in draft_answer.split("\n") if line.strip()]
    claims: List[Claim] = []

    for raw_line in lines:
        is_bullet = raw_line.startswith("•") or raw_line.startswith("-") or raw_line.startswith("*")
        clean_prefix = re.sub(r"^[\s•\-*]+(?:\d+\.)?\s*", "", raw_line).strip()

        # Check if line is purely meta/intro/provenance
        is_meta = bool(META_LINE_PATTERNS.match(clean_prefix))

        # Citation markers [N]
        citation_indices = [int(m) for m in re.findall(r"\[(\d+)\]", raw_line)]

        # Clean text without [N] markers
        text_without_cites = re.sub(r"\[\d+\]", "", clean_prefix).strip()
        tokens = _extract_substantive_tokens(text_without_cites)

        # Factual assessment:
        # A statement is factual if it is not a structural meta header, has substantive length,
        # and asserts policy directives, standards, numbers, or rules.
        has_directive = any(w in DIRECTIVE_WORDS for w in tokens)
        has_numbers = bool(_extract_numbers_and_entities(text_without_cites))
        is_substantive_len = len(text_without_cites) >= 15 and len(tokens) >= 2

        is_factual = (not is_meta) and (is_bullet or has_directive or has_numbers or is_substantive_len)

        claims.append(Claim(
            raw_line=raw_line,
            cleaned_text=text_without_cites,
            citation_indices=citation_indices,
            is_factual=is_factual,
            is_meta=is_meta,
        ))

    return claims


def _get_passage_text_for_citation(
    citation_idx: int,
    passages: List[Dict[str, Any]],
    citations: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Retrieves the authoritative source text for citation index N.
    Uses citations list quoted_snippet and links back to the retrieved passage if available.
    """
    texts: List[str] = []

    if citations and 1 <= citation_idx <= len(citations):
        c_entry = citations[citation_idx - 1]
        snippet = c_entry.get("quoted_snippet") or c_entry.get("passage_text") or c_entry.get("text") or ""
        doc_meta = f"{c_entry.get('document_title', '')} {c_entry.get('document_identifier', '')} {c_entry.get('document', '')} {c_entry.get('filename', '')}"
        if snippet:
            texts.append(f"{doc_meta} {snippet}")
        # Also check matching passage by passage_id or filename
        p_id = c_entry.get("passage_id")
        fname = c_entry.get("filename") or c_entry.get("saved_filename") or c_entry.get("document")
        if p_id or fname:
            for p in passages:
                if (p_id and p.get("passage_id") == p_id) or (fname and (p.get("saved_filename") == fname or p.get("metadata", {}).get("filename") == fname or p.get("original_filename") == fname)):
                    p_text = p.get("text", "")
                    p_m = p.get("metadata", {})
                    p_meta_str = f"{p_m.get('document_title', '')} {p_m.get('document_identifier', '')} {p_m.get('policy_or_document_identifier', '')}"
                    combined = f"{p_meta_str} {p_text}".strip()
                    if combined and combined not in texts:
                        texts.append(combined)

    # Fallback to direct passages indexing if citations list is absent or index out of range
    if not texts and 1 <= citation_idx <= len(passages):
        p_entry = passages[citation_idx - 1]
        p_text = p_entry.get("text", "")
        p_m = p_entry.get("metadata", {})
        p_meta_str = f"{p_m.get('document_title', '')} {p_m.get('document_identifier', '')} {p_m.get('policy_or_document_identifier', '')} {p_entry.get('saved_filename', '')}"
        if p_text:
            texts.append(f"{p_meta_str} {p_text}".strip())

    return " ".join(texts)


def _verify_single_clause_grounding(
    clause_text: str,
    clause_cites: List[int],
    passages: List[Dict[str, Any]],
    citations: Optional[List[Dict[str, Any]]] = None,
    question: Optional[str] = None,
) -> Tuple[bool, List[int], List[str]]:
    """
    Verifies grounding of a single discrete assertion/clause against its citations.
    Returns (is_supported, supporting_citations, failure_reasons).
    """
    supporting_citations: List[int] = []
    failure_reasons: List[str] = []

    clause_tokens = _extract_substantive_tokens(clause_text)
    clause_entities = _extract_numbers_and_entities(clause_text)
    q_numbers: Set[str] = set()
    q_tokens: Set[str] = set()
    if question:
        q_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", question.lower()))
        q_tokens = set(_extract_substantive_tokens(question))

    for c_idx in clause_cites:
        cited_text = _get_passage_text_for_citation(c_idx, passages, citations)
        if not cited_text:
            continue
        cited_text_lower = cited_text.lower()

        # 1. Semantic Polarity Check
        polarity_ok, pol_reason = _check_semantic_polarity(clause_text, cited_text)
        if not polarity_ok:
            failure_reasons.append(pol_reason)

        # 2. Entity and Value Matching
        p_entities = _extract_numbers_and_entities(cited_text)
        has_cited_policy_val = bool(p_entities) or len([t for t in clause_tokens if t in cited_text_lower]) >= 2
        unmatched_entities = [
            ent for ent in clause_entities
            if ent not in cited_text_lower
            and ent not in p_entities
            and not (question and has_cited_policy_val and re.sub(r"[kmhr$%,]+$", "", ent) in q_numbers)
            and not any(part in cited_text_lower for part in re.split(r"[\s\-_]+", ent) if len(part) >= 4 and part not in ("policy", "document"))
        ]
        entities_ok = (len(unmatched_entities) == 0)
        if not entities_ok:
            failure_reasons.append(f"unmatched_entities_{unmatched_entities}")

        # 3. Relational & Comparator Check (greater than vs under, before vs after)
        rel_ok, rel_reason = _check_relational_and_comparator_alignment(clause_text, cited_text)
        if not rel_ok:
            failure_reasons.append(rel_reason)

        # 4. Argument Role Inversion Check (vendor indemnifies company vs company indemnifies vendor)
        arg_ok, arg_reason = _check_argument_roles(clause_text, cited_text)
        if not arg_ok:
            failure_reasons.append(arg_reason)

        # 5. Obligation vs Exemption Check (must attend vs may skip)
        best_sent = _find_best_matching_sentence(clause_text, cited_text)
        oblig_ok, oblig_reason = _check_obligation_alignment(clause_text, best_sent)
        if not oblig_ok:
            failure_reasons.append(oblig_reason)

        # 6. Quantitative Condition Threshold Check (dropping 50 miles, $500, 30 days)
        thresh_ok, thresh_reason = _check_quantitative_thresholds(clause_text, cited_text)
        if not thresh_ok:
            failure_reasons.append(thresh_reason)

        # 7. Exception and Conditionality Check
        cond_ok, cond_reason = _check_exception_and_condition_alignment(clause_text, cited_text)
        if not cond_ok:
            failure_reasons.append(cond_reason)

        if not (polarity_ok and entities_ok and rel_ok and arg_ok and oblig_ok and thresh_ok and cond_ok):
            continue

        # 4. Trigram / N-gram matching
        raw_words = clause_text.lower().split()
        ngram_matched = False
        for i in range(len(raw_words) - 2):
            trigram = " ".join(raw_words[i:i+3])
            trigram_clean = re.sub(r"[^\w\s]", "", trigram).strip()
            if len(trigram_clean) >= 10 and trigram_clean in cited_text_lower:
                ngram_matched = True
                break

        # 5. Token Overlap Ratio and Payload Verification
        _CONCLUSION_CONNECTORS = {
            "not", "no", "yes", "automatically", "conditional", "conditionally",
            "because", "therefore", "since", "within", "under", "requires",
            "applied", "applies", "remaining", "conclusion",
        }
        matched_tokens = [tok for tok in clause_tokens if tok in cited_text_lower]
        missing_tokens = []
        for tok in clause_tokens:
            if tok in cited_text_lower:
                continue
            if tok == "retaining" and "retain" in cited_text_lower:
                continue
            if tok in ("carried", "carry") and "carry-over" in cited_text_lower:
                continue
            if question and tok in q_tokens and len(matched_tokens) >= 2:
                continue
            if question and tok in _CONCLUSION_CONNECTORS and len(matched_tokens) >= 3:
                continue
            missing_tokens.append(tok)
        effective_total = len(matched_tokens) + len(missing_tokens)
        overlap_ratio = (len(matched_tokens) / effective_total) if effective_total else 0.0

        # Prevent continuation hallucination:
        # If >= 3 substantive tokens are missing or > 40% of substantive tokens are missing,
        # the claim asserts ungrounded payload!
        has_heavy_missing_payload = (
            len(missing_tokens) >= 3 or
            (len(missing_tokens) >= 2 and len(clause_tokens) <= 4) or
            (overlap_ratio < 0.60 and not ngram_matched)
        )
        if has_heavy_missing_payload and not (len(clause_tokens) <= 2 and len(matched_tokens) == len(clause_tokens)):
            failure_reasons.append(f"ungrounded_payload_{missing_tokens[:3]}")
            continue

        is_substantiated = (
            (ngram_matched and entities_ok and not has_heavy_missing_payload) or
            (overlap_ratio >= 0.50 and entities_ok and len(matched_tokens) >= 2 and not has_heavy_missing_payload) or
            (len(clause_tokens) <= 2 and len(matched_tokens) == len(clause_tokens) and entities_ok)
        )

        if is_substantiated:
            supporting_citations.append(c_idx)

    is_supported = (len(supporting_citations) > 0)
    return is_supported, supporting_citations, failure_reasons


def verify_claim_grounding(
    claim: Claim,
    passages: List[Dict[str, Any]],
    citations: Optional[List[Dict[str, Any]]] = None,
    question: Optional[str] = None,
) -> None:
    """
    Verifies claim grounding against its cited passage(s), supporting compound clauses.
    Populates claim.is_supported, claim.invalid_indices, claim.failure_reasons, and supporting_citations.
    """
    max_valid = max(len(citations or []), len(passages or []))
    claim_tokens = _extract_substantive_tokens(claim.cleaned_text)
    claim_entities = _extract_numbers_and_entities(claim.cleaned_text)

    # Check for invalid / out-of-range indices
    for idx in claim.citation_indices:
        if idx < 1 or idx > max_valid:
            claim.invalid_indices.append(idx)

    if claim.invalid_indices:
        claim.failure_reasons.append(f"invalid_citation_index_{claim.invalid_indices}")
        claim.is_supported = False
        return

    # Check for uncited factual claim
    if claim.is_factual and not claim.citation_indices:
        claim.failure_reasons.append("uncited_factual_claim")
        clauses = _split_into_clauses(claim.raw_line)
        all_cl_ok = True
        for cl_text, _ in clauses:
            cl_tokens = _extract_substantive_tokens(cl_text)
            cl_entities = _extract_numbers_and_entities(cl_text)
            cl_grounded = False
            for p in passages:
                p_text = p.get("text", "")
                p_meta = p.get("metadata", {})
                meta_str = f"{p_meta.get('document_title', '')} {p_meta.get('document_identifier', '')} {p_meta.get('policy_or_document_identifier', '')} {p.get('saved_filename', '')} {p.get('original_filename', '')}"
                full_p_text = f"{meta_str} {p_text}".lower()

                # Polarity, relational, argument role, obligation, and condition checks
                pol_ok, _ = _check_semantic_polarity(cl_text, p_text)
                rel_ok, _ = _check_relational_and_comparator_alignment(cl_text, p_text)
                arg_ok, _ = _check_argument_roles(cl_text, p_text)
                best_p_sent = _find_best_matching_sentence(cl_text, p_text)
                oblig_ok, _ = _check_obligation_alignment(cl_text, best_p_sent)
                thresh_ok, _ = _check_quantitative_thresholds(cl_text, p_text)
                cond_ok, _ = _check_exception_and_condition_alignment(cl_text, p_text)
                if not pol_ok or not rel_ok or not arg_ok or not oblig_ok or not thresh_ok or not cond_ok:
                    continue

                m_toks = [t for t in cl_tokens if t in full_p_text]
                m_ratio = (len(m_toks) / len(cl_tokens)) if cl_tokens else 0.0

                pure_numbers = {e for e in cl_entities if re.match(r"^\$?\d+(?:\.\d+)?%?$", e)}
                unmatched_numbers = [n for n in pure_numbers if n not in full_p_text]
                p_e = _extract_numbers_and_entities(f"{meta_str} {p_text}")
                unmatched_e = [e for e in cl_entities if e not in full_p_text and e not in p_e and not any(part in full_p_text for part in re.split(r"[\s\-_]+", e) if len(part) >= 4 and part not in ("policy", "document"))]

                raw_w = cl_text.lower().split()
                ngram_match = False
                for i in range(len(raw_w) - 2):
                    tri = " ".join(raw_w[i:i+3])
                    tri_clean = re.sub(r"[^\w\s]", "", tri).strip()
                    if len(tri_clean) >= 10 and tri_clean in full_p_text:
                        ngram_match = True
                        break

                if (
                    (ngram_match and len(unmatched_numbers) == 0 and len(unmatched_e) == 0) or
                    (m_ratio >= 0.30 and len(unmatched_numbers) == 0 and len(unmatched_e) == 0 and len(m_toks) >= 2) or
                    (len(m_toks) >= 3 and len(unmatched_numbers) == 0 and len(unmatched_e) == 0) or
                    (len(cl_tokens) <= 2 and len(m_toks) == len(cl_tokens))
                ):
                    cl_grounded = True
                    break

            if not cl_grounded:
                all_cl_ok = False
                break

        claim.is_supported = all_cl_ok
        return

    # If it's a meta line without citations, it doesn't need passage grounding
    if claim.is_meta and not claim.citation_indices:
        claim.is_supported = True
        return

    # Decompose into constituent clauses if compound sentence
    clauses = _split_into_clauses(claim.raw_line)

    if len(clauses) > 1:
        # Every material clause in a compound statement must be substantiated
        all_clauses_supported = True
        all_reasons: List[str] = []
        for cl_text, cl_cites in clauses:
            c_supp, s_cites, c_reasons = _verify_single_clause_grounding(cl_text, cl_cites, passages, citations, question=question)
            if c_supp:
                claim.supporting_citations.extend(s_cites)
            else:
                all_clauses_supported = False
                all_reasons.extend(c_reasons or ["unsupported_compound_clause"])

        if all_clauses_supported:
            claim.is_supported = True
            claim.supporting_citations = list(set(claim.supporting_citations))
        else:
            claim.is_supported = False
            claim.failure_reasons.extend(all_reasons)
            if "unsupported_cited_claim" not in claim.failure_reasons:
                claim.failure_reasons.append("unsupported_cited_claim")
        return

    # Single-clause claim validation
    c_supp, s_cites, c_reasons = _verify_single_clause_grounding(
        claim.cleaned_text, claim.citation_indices, passages, citations, question=question
    )
    if c_supp:
        claim.is_supported = True
        claim.supporting_citations = s_cites
    else:
        claim.is_supported = False
        claim.failure_reasons.extend(c_reasons)
        if "unsupported_cited_claim" not in claim.failure_reasons:
            claim.failure_reasons.append("unsupported_cited_claim")


def audit_citations_and_claims(
    draft_answer: str,
    passages: List[Dict[str, Any]],
    citations: Optional[List[Dict[str, Any]]] = None,
    question: Optional[str] = None,
) -> CitationAuditResult:
    """
    Audits a draft answer end-to-end for citation precision and claim grounding.
    Generates structured critic issues and a pruned draft answer if any claims fail.
    """
    claims = extract_claims_from_draft(draft_answer)
    max_valid = max(len(citations or []), len(passages or []))

    supported_claims: List[Claim] = []
    unsupported_claims: List[Claim] = []
    invalid_index_claims: List[Claim] = []
    uncited_factual_claims: List[Claim] = []
    issues: List[Dict[str, Any]] = []

    for c in claims:
        verify_claim_grounding(c, passages, citations, question=question)

        if c.invalid_indices:
            invalid_index_claims.append(c)
            issues.append({
                "issue_type": "missing_or_incorrect_citation",
                "description": (
                    f"Claim '{c.cleaned_text[:80]}' references citation index(es) {c.invalid_indices} "
                    f"which exceed available citations ({max_valid})."
                ),
                "evidence": f"Invalid citation numbers: {c.invalid_indices}",
                "severity": "HIGH",
                "draft_excerpt": c.raw_line,
            })
        elif "uncited_factual_claim" in c.failure_reasons:
            uncited_factual_claims.append(c)
            issues.append({
                "issue_type": "missing_or_incorrect_citation",
                "description": (
                    f"Factual policy assertion lacks source citation: '{c.cleaned_text[:90]}'."
                ),
                "evidence": f"Uncited statement: '{c.cleaned_text[:120]}'",
                "severity": "MEDIUM",
                "draft_excerpt": c.raw_line,
            })
            if c.is_supported and c.is_factual:
                supported_claims.append(c)
        elif not c.is_supported and c.is_factual:
            unsupported_claims.append(c)
            desc = f"Claim '{c.cleaned_text[:80]}' cites [{c.citation_indices}], but is not supported by the cited passage."
            if any("polarity_reversal" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' reverses the polarity (affirmative vs negative) of the cited passage."
            elif any("comparator_inversion" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' inverts a comparator relation (e.g. greater than vs under) from the cited passage."
            elif any("temporal_inversion" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' inverts a temporal relation (e.g. before vs after) from the cited passage."
            elif any("argument_role_inversion" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' reverses party or obligation roles (subject vs object) from the cited passage."
            elif any("obligation_reversal" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' converts an explicit policy obligation into an exemption or omission."
            elif any("omitted_conditional_numerical_threshold" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' omits a mandatory numerical constraint or threshold from the cited passage."
            elif any("dropped_exception_clause" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' converts a conditional prohibition into an absolute blanket prohibition."
            elif any("exception_reversal" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' inverts or omits an explicit exception clause from the cited passage."
            elif any("conditionality_loss" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' drops a mandatory condition or approval requirement from the cited passage."
            elif any("unmatched_entities" in r for r in c.failure_reasons):
                desc = f"Claim '{c.cleaned_text[:80]}' references entities, dates, or attributes not present in the cited passage."
            elif any("unsupported_compound_clause" in r for r in c.failure_reasons):
                desc = f"Compound claim '{c.cleaned_text[:80]}' contains an ungrounded clause not supported by the cited passages."

            issues.append({
                "issue_type": "unsupported_cited_claim",
                "description": desc,
                "evidence": f"Claim: '{c.cleaned_text[:100]}' | Reasons: {c.failure_reasons}",
                "severity": "HIGH",
                "draft_excerpt": c.raw_line,
            })
        elif c.is_supported and c.is_factual:
            supported_claims.append(c)

    # Build safe pruned draft answer
    pruned_lines: List[str] = []
    has_pruned = False

    for c in claims:
        if c.is_meta:
            pruned_lines.append(c.raw_line)
        elif c.is_supported:
            pruned_lines.append(c.raw_line)
        else:
            has_pruned = True
            # Omit unsupported or invalidly cited line

    # If no substantive supported claim survived, pruned draft is empty
    substantive_survived = [c for c in supported_claims if c.is_factual]
    if not substantive_survived and any(c.is_factual for c in claims):
        pruned_draft = ""
    else:
        pruned_draft = "\n".join(pruned_lines).strip()

    is_completely_grounded = (len(unsupported_claims) == 0 and len(invalid_index_claims) == 0 and len(uncited_factual_claims) == 0)

    return CitationAuditResult(
        claims=claims,
        supported_claims=supported_claims,
        unsupported_claims=unsupported_claims,
        invalid_index_claims=invalid_index_claims,
        uncited_factual_claims=uncited_factual_claims,
        issues=issues,
        is_completely_grounded=is_completely_grounded,
        pruned_draft_answer=pruned_draft,
        has_pruned_claims=has_pruned,
    )
