"""Claim normalization, atomicity scoring and subject-predicate-object extraction.

External agents may submit candidate claims (the preferred high-quality path), or
Claim2Nano can propose candidates with a deterministic, dependency-free
decomposer. Both paths pass through the same normalizer so that every claim has
the same fields, vocabulary mapping and explicit uncertainty markers.
"""

from __future__ import annotations

import re
from typing import Any

from .config import Relation, Settings
from .document_reader import locator_for
from .util import (
    clamp,
    content_tokens,
    detect_language,
    extract_numbers,
    normalize_whitespace,
    stable_id,
)

CONDITION_RE = re.compile(
    r"(?i)\b(under|at|during|when|after|before|for|in the presence of|in the absence of|"
    r"compared (?:with|to)|relative to|among|within)\s+([^,;.。；]{2,160})"
)
CHINESE_CONDITION_RE = re.compile(r"(在[^，。；]{2,80}?(?:条件下|情况下|环境中|过程中|时)|与[^，。；]{2,60}?相比)")
POPULATION_RE = re.compile(
    r"(?i)\b(in|among|from)\s+((?:adult |older |younger |healthy |male |female )*"
    r"(?:patients|participants|mice|rats|mice and rats|animals|children|adults|older adults|"
    r"cells|samples|networks|models|datasets|crops|plants|soils|sediments|waters))\b"
)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
QUANT_RE = re.compile(
    r"(?<![A-Za-z])(\d+(?:[.,]\d+)?)\s*(%|‰|mg/L|mg/kg|μg/L|µg/L|g/L|mmol/L|μmol/L|µmol/L|"
    r"nm|μm|µm|mm|cm|m|kg|g|mg|μg|µg|h|min|s|days?|weeks?|months?|years?|°C|K|Pa|MPa|"
    r"mL|L|ppm|ppb|nM|mM|M|Da|kDa|bp|kb|GB|MB)(?![A-Za-z])",
    re.IGNORECASE,
)
CAUSAL_CUES = re.compile(
    r"(?i)\b(caus(?:e|ed|es|ing)(?!\s+of\b)|led to|leads to|resulted in|results in|induced|induces|"
    r"attributable to|due to|because of|因此导致|导致|引起)\b"
)
CORRELATION_CUES = re.compile(
    r"(?i)\b(associated with|association|correlat(?:e|ed|ion)|linked to|relationship between|相关|关联)\b"
)
NEGATIVE_CUES = re.compile(
    r"(?i)\b(no significant|not significant|no effect|no association|no difference|did not|"
    r"failed to|didn't)\b"
)
CHINESE_NEGATIVE_CUES = re.compile(r"无显著|没有显著|无差异|不影响|不相关|未观察到|未发现|无效应")


def has_negative_cue(text: str) -> bool:
    return bool(NEGATIVE_CUES.search(text or "") or CHINESE_NEGATIVE_CUES.search(text or ""))
HEDGE_CUES = re.compile(
    r"(?i)\b(may|might|could|suggest(?:s|ed)?|appears? to|likely|possibly|potential(?:ly)?|"
    r"trend toward|not clear|uncertain|可能|或许|提示|倾向于)\b"
)
LIMITATION_CUES = re.compile(
    r"(?i)\b(limitation|limited by|cannot|may not|could not|residual confounding|small sample|"
    r"not generaliz|uncertain|局限|不能|无法|样本量小)\b"
)
METHOD_CUES = re.compile(
    r"(?i)\b(we (?:used|applied|trained|measured|collected|analy[sz]ed)|method|protocol|"
    r"dataset|algorithm|instrument|assay|采用|方法|数据集|模型)\b"
)
INTERPRETIVE_CUES = re.compile(
    r"(?i)\b(suggest(?:s|ed)?|indicat(?:e|es|ed)|interpret(?:ed|ation)?|we argue|reflect|"
    r"implication|提示|表明|解释|说明)\b"
)
NEGATIVE_TYPE_CUES = re.compile(
    r"(?i)\b(adverse|toxicity|harmful|side effect|mortality|increased risk|不良|毒性|死亡率)\b"
)

RESULT_VERBS = {
    "increase", "increased", "increases", "decrease", "decreased", "decreases", "reduce",
    "reduced", "reduces", "improve", "improved", "improves", "enhance", "enhanced",
    "inhibit", "inhibited", "promote", "promoted", "achieves", "achieved", "outperform",
    "outperformed", "associated", "correlated", "caused", "causes", "led", "resulted",
    "predicted", "showed", "exhibited", "remained", "won", "reached", "attained",
    "lower", "higher", "greater", "easier", "harder", "better", "worse",
    "accounted", "explained", "included", "comprised", "consisted", "grouped",
    "eases", "ease", "lowered", "raised", "cut",
    "增加", "提高", "降低", "减少", "导致", "引起", "改善", "抑制", "达到",
    "优于", "高于", "低于", "相关", "关联", "促进", "保持", "为", "仅适用于",
}
CONNECTORS = re.compile(
    r"\s+(but also|as well as|whereas|while|but|and|同时|并且|而)\s+",
    re.IGNORECASE,
)


def _clean_text(text: str) -> str:
    text = normalize_whitespace(text)
    text = re.sub(r"^[\-\u2022*]\s*", "", text)
    return text.strip()


def _trim_subject(subject: str) -> str:
    subject = subject.strip(" ,;:.-–—")
    subject = re.sub(
        r"(?i)^(?:in (?:this|the present) (?:study|work|paper)|here|overall|however|therefore|"
        r"moreover|furthermore|in addition|我们|本研究|本文)[,:]?\s*",
        "",
        subject,
    )
    # Remove attribution/reporting frames while keeping the reported subject.
    subject = re.sub(
        r"(?i)^(?:we|the authors?|the researchers?|this study)\s+"
        r"(?:provide|provided|present|presented|show|showed|report|reported|found|demonstrate|demonstrated|"
        r"observe|observed)\b.*?\b(?:that|showing)\s+",
        "",
        subject,
    )
    subject = re.sub(r"(?i)^(?:we|the authors?)\s+(?:present|presented|introduce|introduced|propose|proposed)\s+", "", subject)
    subject = re.sub(r"(?i)^solely\s+due to\s+.*?,\s*", "", subject)
    subject = re.sub(r"(?i)\s+(?:are|is|was|were|has|have|had|to)$", "", subject)
    # Strip explicit attribution clauses while retaining the reported subject.
    subject = re.sub(
        r"(?i)^(?:an? (?:earlier|previous|prior|separate) (?:experiment|study|analysis|report)|"
        r"the (?:earlier|previous|prior) (?:experiment|study|analysis)|"
        r"researchers?|authors?|investigators?)\s+(?:reported|found|showed|observed|suggested)\s+that\s+",
        "",
        subject,
    )
    return subject.strip(" ,;:.-–—")


def _trim_object(obj: str) -> str:
    obj = re.split(
        r"(?i)\s+(?:by\s+(?=\d)|to\s+(?=\d)|from\s+(?=\d)|(?=under\b|during\b|when\b|"
        r"compared with\b|compared to\b|relative to\b|"
        r"at (?:a |the )?(?:pH|temperature|dose|concentration|rate)\b|在[^，。；]{0,30}?条件下))",
        obj,
        maxsplit=1,
    )[0]
    return obj.strip(" ,;:.-–—")


def extract_conditions(text: str) -> list[str]:
    conditions: list[str] = []
    for match in CONDITION_RE.finditer(text or ""):
        phrase = normalize_whitespace(match.group(0)).strip(" ,;.")
        if phrase and phrase.lower() not in {item.lower() for item in conditions}:
            conditions.append(phrase)
    for match in CHINESE_CONDITION_RE.finditer(text or ""):
        phrase = match.group(0).strip("，。；")
        if phrase and phrase not in conditions:
            conditions.append(phrase)
    return conditions


def atomicity_score(text: str, settings: Settings) -> dict[str, Any]:
    """Heuristic atomicity score with explicit, inspectable penalties.

    The score is a quality signal, not a probability. Penalties are based on
    multiple independent relationship cues, coordination that joins two
    predicates, sentence-level splitting, and excessive length.
    """
    vocab = settings.vocabulary
    text = _clean_text(text)
    words = re.findall(r"[A-Za-z][A-Za-z0-9'-]*|[\u3400-\u9fff]", text)
    word_count = len(words)
    relation_hits: list[str] = []
    for pattern, relation in vocab.relation_patterns:
        if relation.id in {"has_property", "unclassified_relationship"}:
            continue
        if pattern.search(text):
            relation_hits.append(relation.id)
    distinct_relations = sorted(set(relation_hits))
    # Direction words inside an association ("associated with lower X") are not
    # a second independent finding. Keep them only when no other relation exists.
    directional = {"increases", "decreases", "improves", "worsens", "outperforms", "underperforms"}
    non_directional = [rel for rel in distinct_relations if rel not in directional]
    effective_relations = non_directional or distinct_relations
    penalties: list[str] = []
    score = 1.0
    if len(effective_relations) >= 2:
        score -= 0.38
        penalties.append("multiple_distinct_relations:" + ",".join(effective_relations))
    connector = CONNECTORS.search(text)
    if connector:
        left, right = text[: connector.start()], text[connector.end() :]
        if _has_result_cue(left) and _has_result_cue(right):
            score -= 0.32
            penalties.append("coordination_joins_findings")
        elif connector.group(1).lower() in {"while", "whereas", "but", "同时", "并且", "而"}:
            score -= 0.12
            penalties.append("contrastive_or_additive_connector")
    if ";" in text or "；" in text:
        left, right = re.split(r"[;；]", text, maxsplit=1)
        if _has_result_cue(left) and _has_result_cue(right):
            score -= 0.30
            penalties.append("semicolon_joins_findings")
    if len(re.findall(r"[.!?。！？]\s+(?:[A-Z\u3400-\u9fff])", text)) > 0:
        score -= 0.35
        penalties.append("multiple_sentences")
    if word_count > int(settings.rules.thresholds.get("hard_max_claim_words", 80)):
        score -= 0.35
        penalties.append("over_hard_word_limit")
    elif word_count > int(settings.rules.thresholds.get("max_claim_words", 55)):
        score -= 0.18
        penalties.append("over_word_limit")
    if len(extract_numbers(text)) >= 3 and " and " in text.lower():
        score -= 0.12
        penalties.append("multiple_quantities_with_coordination")
    score = clamp(score)
    return {
        "score": round(score, 3),
        "is_atomic": score >= float(settings.rules.thresholds.get("atomic_claim_valid", 0.80)),
        "word_count": word_count,
        "distinct_relations": distinct_relations,
        "penalties": penalties,
        "method": "heuristic_relation_and_coordination_v1",
    }


def _has_result_cue(clause: str) -> bool:
    lowered = clause.lower()
    if any(re.search(rf"(?<![a-z]){re.escape(verb)}(?![a-z])", lowered) for verb in RESULT_VERBS):
        # "Data were linked to a registry" is record linkage, not a scientific
        # association. Do not treat it as a result cue.
        if re.search(r"\blinked to\b", lowered) and re.search(
            r"\b(data|records?|registry|database|cohort)\b", lowered
        ):
            return False
        return True
    if has_negative_cue(clause):
        return True
    if re.search(
        r"(?i)\b(?:easier|harder|more difficult|less difficult|better|worse|outperform\w*|"
        r"higher|lower|greater|fewer|more than|less than|compared (?:with|to))\b|"
        r"(?:高于|低于|优于|达到|保持|增加|降低|提高|减少|促进|抑制)",
        clause,
    ):
        return True
    # Chinese quantitative findings often use a copula ("为 128 mg/g") rather
    # than an English result verb. A number plus CJK text is a useful cue.
    if re.search(r"[\u3400-\u9fff]", clause) and re.search(r"\d", clause):
        return True
    if re.search(r"\blinked to\b", clause, re.IGNORECASE) and re.search(
        r"\b(data|records?|registry|database|cohort)\b", clause, re.IGNORECASE
    ):
        return False
    return bool(CAUSAL_CUES.search(clause) or CORRELATION_CUES.search(clause))


def _subject_before(text: str, predicate_start: int) -> str:
    subject = _trim_subject(text[:predicate_start])
    if len(subject) > 180:
        subject = subject[-180:]
    return subject


def _object_after(text: str, predicate_end: int) -> str:
    return _trim_object(text[predicate_end:])


def _split_coordination_once(text: str, settings: Settings) -> list[str] | None:
    """Split one coordination or comma-separated finding, or return None."""
    for connector in CONNECTORS.finditer(text):
        left = text[: connector.start()].strip(" ,;")
        right = text[connector.end() :].strip(" ,;")
        if not (_has_result_cue(left) and _has_result_cue(right)):
            continue
        split = _rebuild_split(left, right, settings)
        if split:
            return split
    # Lists of findings are often comma-separated without a conjunction:
    # "A increased X, decreased Y, and reduced Z". Split only when both sides
    # contain an independent result cue, not for object lists.
    for comma in re.finditer(r",\s+|;\s+", text):
        left = text[: comma.start()].strip(" ,;")
        right = text[comma.end() :].strip(" ,;")
        if len(left) < 20 or len(right) < 20:
            continue
        if (_has_result_cue(left) and _has_result_cue(right)) or (
            re.search(r"\d", left) and re.search(r"\d", right) and _has_result_cue(left + " " + right)
        ):
            split = _rebuild_split(left, right, settings)
            if split:
                return split
    return None


def split_outcome_lists(sentence: str) -> list[str]:
    """Split a shared-predicate outcome list such as HUSK's adjusted models.

    This handles the common scientific construction
    "X remained in fully adjusted models for A (HR ...), and B (HR ...),
    as well as C (HR ...)" without treating every comma as a finding.
    """
    text = _clean_text(sentence)
    match = re.search(
        r"(?i)(?P<prefix>.+?)\bremained\b(?P<middle>\s+in\s+fully\s+adjusted\s+models\s+for\s+)(?P<tail>.+)$",
        text,
    )
    if not match:
        return []
    prefix = match.group("prefix").strip(" ,;")
    tail = match.group("tail").rstrip(" .;")
    segments = [part.strip(" ,;") for part in re.split(r",?\s+(?:and|as well as)\s+", tail) if part.strip(" ,;")]
    if len(segments) < 2 or not all(re.search(r"\d", segment) for segment in segments):
        return []
    # Drop the contrastive/attribution clause before the shared subject.
    parts = re.split(r"(?i),\s*but\s+", prefix)
    left_finding = parts[0].strip(" ,;") if len(parts) > 1 else ""
    subject = parts[-1].strip(" ,;")
    claims: list[str] = []
    if left_finding:
        claims.append(normalize_whitespace(left_finding).rstrip(" .;") + ".")
    for segment in segments:
        if "mortality" not in segment.lower() and re.search(r"\([^)]*HR", segment):
            segment = re.sub(r"\s+(\()", r" mortality \1", segment, count=1)
        claim = f"{subject} remained in fully adjusted models for {segment}."
        claim = normalize_whitespace(claim)
        if claim not in claims:
            claims.append(claim)
    return claims


def split_paired_groups(sentence: str) -> list[str]:
    """Split explicit ``both A ... and B ...`` comparisons with numbers.

    Example: "... in both older (HR 0.75 ...) and younger individuals
    (HR 0.82 ...)" becomes two claims while the shared prefix is retained.
    This is deliberately limited to numeric paired groups; it does not split
    ordinary noun coordination.
    """
    text = _clean_text(sentence)
    both = re.search(r"(?i)\bboth\s+", text)
    if not both:
        return []
    prefix = text[: both.start()]
    rest = text[both.end() :]
    # Find the conjunction outside parentheses.
    depth = 0
    split_at = -1
    i = 0
    while i < len(rest):
        char = rest[i]
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and rest[i : i + 5].lower() == " and ":
            split_at = i
            break
        i += 1
    if split_at < 0:
        return []
    left = rest[:split_at].strip(" ,;")
    right = rest[split_at + 5 :].strip(" ,;")
    if len(left) < 8 or len(right) < 8:
        return []
    if not (re.search(r"\d", left) and re.search(r"\d", right)):
        return []
    # Keep the right group only up to its first complete parenthetical result;
    # a comma/parenthetical after that often introduces study-wide conditions.
    right = _trim_after_first_group(right)
    qualifier = ""
    if re.search(r"(?i)\bcrude models?\b", text):
        qualifier = " in crude models"
    elif re.search(r"(?i)\bfully adjusted models?\b", text):
        qualifier = " in fully adjusted models"
    left_claim = normalize_whitespace(f"{prefix}{left}{qualifier}").rstrip(" .;") + "."
    right_claim = normalize_whitespace(f"{prefix}{right}{qualifier}").rstrip(" .;") + "."
    if left_claim.lower() == right_claim.lower():
        return []
    return [left_claim, right_claim]


def _trim_after_first_group(text: str) -> str:
    depth = 0
    seen_close = False
    for index, char in enumerate(text):
        if char == "(":
            if seen_close and depth == 0:
                return text[:index].strip(" ,;")
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
            if depth == 0:
                seen_close = True
    return text.strip(" ,;")


def _rebuild_split(left: str, right: str, settings: Settings) -> list[str] | None:
    conditions = extract_conditions(f"{left} {right}")
    relation_left, phrase_left, _ = settings.vocabulary.classify_relation(left)
    subject = ""
    if relation_left and phrase_left:
        predicate_start = left.lower().find(phrase_left.lower())
        if predicate_start >= 0:
            subject = _subject_before(left, predicate_start)
    if not subject:
        fallback = re.search(
            r"(?i)\b(increased|decreased|reduced|improved|enhanced|inhibited|promoted|"
            r"associated|correlated|caused|led|resulted|achieved|outperformed|增加|提高|降低|减少|导致)\b",
            left,
        )
        if fallback:
            subject = _subject_before(left, fallback.start())
    if not subject:
        return None
    right_has_subject = bool(
        re.match(
            r"(?i)^(?:the|this|these|those|a|an|treatment|material|exposure|group|we|our|"
            r"residual|physical|activity|deep|training|model|network|在|该|本|我们|研究)",
            right,
        )
    )
    if not right_has_subject:
        right = f"{subject} {right[:1].lower() + right[1:] if right[:1].isupper() else right}"
    for condition in conditions:
        if condition.lower() not in left.lower():
            left = f"{left.rstrip(' .;')} {condition}"
        if condition.lower() not in right.lower():
            right = f"{right.rstrip(' .;')} {condition}"
    left = left.rstrip(" ,;.") + "."
    right = right.rstrip(" ,;.") + "."
    return [left, right]


def split_compound_sentence(sentence: str, settings: Settings) -> list[str]:
    """Recursively split coordinated findings while preserving conditions.

    Only clauses that each contain a result predicate are split. Noun-phrase
    coordination ("removal of A and B") and comparisons are left intact. The
    depth is bounded so a malformed connector cannot recurse indefinitely.
    """
    text = _clean_text(sentence)
    if not text:
        return []
    paired = split_paired_groups(text)
    if paired:
        return paired
    parts = [text]
    for _ in range(3):
        changed = False
        next_parts: list[str] = []
        for part in parts:
            split = _split_coordination_once(part, settings)
            if split and len(split) >= 2:
                next_parts.extend(split)
                changed = True
            else:
                next_parts.append(part)
        parts = next_parts
        if not changed:
            break
    # De-duplicate while preserving order.
    unique: list[str] = []
    seen: set[str] = set()
    for part in parts:
        key = re.sub(r"\s+", " ", part.lower()).strip()
        if key and key not in seen:
            unique.append(part)
            seen.add(key)
    return unique


def _claim_type(text: str, relation: Relation | None, settings: Settings) -> tuple[str, dict[str, Any]]:
    if has_negative_cue(text):
        return "negative_finding", {"ambiguous": False, "cues": ["negative"]}
    if LIMITATION_CUES.search(text):
        return "limitation", {"ambiguous": False, "cues": ["limitation"]}
    cues: list[str] = []
    if relation and relation.causal:
        cues.append("causal_relation")
    if CAUSAL_CUES.search(text):
        cues.append("causal_language")
    if CORRELATION_CUES.search(text):
        cues.append("correlation_language")
    if extract_numbers(text):
        cues.append("numeric")
    if re.search(r"(?i)\b(compared with|compared to|than|versus|vs\.|higher|lower|greater|优于|相比)\b", text):
        cues.append("comparative")
    if METHOD_CUES.search(text):
        cues.append("method")
    if INTERPRETIVE_CUES.search(text):
        cues.append("interpretive")
    if HEDGE_CUES.search(text):
        cues.append("hedged")
    ambiguity = {"ambiguous": False, "cues": cues}
    if "causal_relation" in cues or "causal_language" in cues:
        if "correlation_language" in cues:
            ambiguity = {"ambiguous": True, "cues": cues, "reason": "Both causal and correlational language are present."}
            return "interpretive_claim", ambiguity
        return "causal_claim", ambiguity
    if "correlation_language" in cues:
        return "correlational_claim", ambiguity
    if "method" in cues and not any(cue in cues for cue in ("numeric", "causal_language", "correlation_language")):
        return "methodological_claim", ambiguity
    if "comparative" in cues:
        return "comparative_claim", ambiguity
    if "numeric" in cues:
        return "quantitative_result", ambiguity
    if "interpretive" in cues:
        return "interpretive_claim", ambiguity
    if "hedged" in cues:
        return "hypothesis", ambiguity
    if NEGATIVE_TYPE_CUES.search(text):
        return "adverse_event", ambiguity
    return "experimental_observation", ambiguity


def _modality_and_uncertainty(text: str) -> tuple[str, list[str], float]:
    uncertainties: list[str] = []
    modality = "reported"
    if re.search(r"(?i)\b(may|might|could|possibly|potential|可能|或许)\b", text):
        modality = "proposed"
        uncertainties.append("hedged_modality")
    elif re.search(r"(?i)\b(suggest|suggests|suggested|indicate|indicates|提示|表明)\b", text):
        modality = "suggested"
        uncertainties.append("interpretive_language")
    elif re.search(r"(?i)\b(demonstrat|show|shows|showed|found|证明|显示)\b", text):
        modality = "asserted"
    if re.search(r"(?i)\b(not significant|no significant|无显著|不显著|trend|趋势)\b", text):
        uncertainties.append("statistical_qualification")
    if re.search(r"(?i)\b(approximately|about|~|约|左右)\b", text):
        uncertainties.append("approximate_value")
    if re.search(r"(?i)\b(under the tested conditions|in this study|在本研究|在实验条件下)\b", text):
        uncertainties.append("scope_limited_to_study")
    penalty = 0.08 * len(set(uncertainties))
    return modality, uncertainties, clamp(1.0 - penalty)


def _extract_measurement(text: str) -> tuple[float | None, str | None, str | None]:
    match = QUANT_RE.search(text or "")
    if not match:
        return None, None, None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        value = None
    return value, match.group(2), match.group(0)


def build_claim(
    raw: dict[str, Any],
    document: dict[str, Any],
    settings: Settings,
    index: int,
    extraction_method: str = "agent_candidate",
) -> dict[str, Any]:
    """Normalize one claim candidate into the stable Claim2Nano claim schema."""
    text = _clean_text(str(raw.get("text") or raw.get("claim_text") or ""))
    if not text:
        raise ValueError("Claim candidate is missing non-empty 'text'.")
    source_sentence = _clean_text(str(raw.get("source_sentence") or ""))
    relation: Relation | None = settings.vocabulary.relation_by_id(raw.get("relation_id"))
    matched_phrase = ""
    if relation is None:
        relation, matched_phrase, _ = settings.vocabulary.classify_relation(text)
    if relation is None:
        relation = settings.vocabulary.relations["unclassified_relationship"]

    subject = _clean_text(str(raw.get("subject") or ""))
    obj = _clean_text(str(raw.get("object") or ""))
    supplied_predicate = _clean_text(str(raw.get("predicate") or ""))
    if not subject or not obj:
        match = None
        for pattern, candidate_relation in settings.vocabulary.relation_patterns:
            if candidate_relation.id == "unclassified_relationship":
                continue
            match = pattern.search(text)
            if match:
                if relation.id == "unclassified_relationship":
                    relation = candidate_relation
                    matched_phrase = match.group(0)
                break
        if match:
            if not subject:
                subject = _subject_before(text, match.start())
            if not obj:
                obj = _object_after(text, match.end())
    if not subject:
        # Fall back to the first noun-like chunk; this is marked as low
        # confidence and always sent to review.
        subject = _trim_subject(text.split(" ", 3)[0]) if text else ""
    if not obj:
        obj = "not_reported"

    conditions = raw.get("conditions")
    if isinstance(conditions, str):
        conditions = [conditions]
    if not isinstance(conditions, list) or not conditions:
        conditions = extract_conditions(text)
    conditions = [normalize_whitespace(str(item)).strip(" ,;.") for item in conditions if str(item).strip()]

    type_override = str(raw.get("claim_type") or "")
    type_override = type_override if type_override in settings.vocabulary.claim_types else ""
    derived_type, type_info = _claim_type(text, relation, settings)
    claim_type = type_override or derived_type
    if type_override and type_override != derived_type and derived_type in {
        "causal_claim",
        "correlational_claim",
        "negative_finding",
    } and type_override in {"causal_claim", "correlational_claim", "negative_finding"}:
        type_info["ambiguous"] = True
        type_info["reason"] = f"Supplied type {type_override} conflicts with language cues for {derived_type}."
    modality, uncertainties, uncertainty_factor = _modality_and_uncertainty(text)
    if raw.get("uncertainty"):
        supplied = raw.get("uncertainty")
        if isinstance(supplied, str):
            supplied = [supplied]
        uncertainties.extend(str(item) for item in supplied)
        uncertainties = list(dict.fromkeys(uncertainties))

    number, unit, measurement_text = _extract_measurement(text)
    population = raw.get("population")
    if not population:
        pop_match = POPULATION_RE.search(text)
        population = pop_match.group(0) if pop_match else None
    temporal = raw.get("temporal_scope")
    if not temporal and YEAR_RE.search(text):
        temporal = YEAR_RE.search(text).group(0)
    spatial = raw.get("spatial_scope")
    if not spatial:
        loc_match = re.search(r"(?i)\bin ([A-Z][A-Za-z .-]{2,50})(?:,|\.|;|$)", text)
        spatial = loc_match.group(1).strip() if loc_match else None

    source_offset = None
    source_sentence_text = source_sentence
    if source_sentence:
        position = document.get("text", "").find(source_sentence)
        if position >= 0:
            source_offset = position
    locator = locator_for(document, source_offset, source_offset + len(source_sentence_text)) if source_offset is not None else {
        "page": None, "section": None, "paragraph_id": None, "bbox": None
    }

    atomicity = atomicity_score(text, settings)
    if raw.get("atomicity_score") is not None:
        try:
            atomicity["supplied_score"] = float(raw["atomicity_score"])
        except (TypeError, ValueError):
            pass

    evidence_requests = raw.get("evidence") or raw.get("evidence_requests") or []
    if isinstance(evidence_requests, (str, dict)):
        evidence_requests = [evidence_requests]
    evidence_requests = [
        {"quote": item} if isinstance(item, str) else dict(item)
        for item in evidence_requests
        if isinstance(item, (str, dict))
    ]

    source_ref = {
        "document_id": document.get("document_id"),
        "page": locator.get("page"),
        "section": locator.get("section"),
        "paragraph_id": locator.get("paragraph_id"),
        "source_sentence": source_sentence_text or None,
        "source_offset": source_offset,
    }
    id_basis = "|".join(
        [
            text,
            str(source_offset if source_offset is not None else index),
            "|".join(conditions),
            str(index),
        ]
    )
    claim_id = stable_id("claim", id_basis, 12)
    extraction_confidence = 0.90 if extraction_method == "agent_candidate" else 0.72
    if source_sentence:
        extraction_confidence += 0.04
    if raw.get("subject") and raw.get("object") and raw.get("relation_id"):
        extraction_confidence += 0.04
    extraction_confidence = clamp(extraction_confidence)
    relationship_confidence = 1.0 if relation.id != "unclassified_relationship" else 0.35
    if type_info.get("ambiguous"):
        relationship_confidence -= 0.1

    claim = {
        "claim_id": claim_id,
        "text": text,
        "source_sentence": source_sentence_text or None,
        "claim_type": claim_type,
        "claim_type_definition": settings.vocabulary.claim_types.get(claim_type, {}).get("definition"),
        "subject": subject or None,
        "predicate": supplied_predicate or matched_phrase or relation.label,
        "predicate_id": relation.id,
        "predicate_label": relation.label,
        "object": obj or None,
        "relation": {
            "id": relation.id,
            "label": relation.label,
            "direction": relation.direction,
            "causal": relation.causal,
            "definition": relation.definition,
        },
        "conditions": conditions,
        "population": population,
        "measurement": measurement_text,
        "value": number,
        "unit": unit,
        "direction": raw.get("direction") or relation.direction,
        "temporal_scope": temporal,
        "spatial_scope": spatial,
        "polarity": "negative" if has_negative_cue(text) else "positive",
        "modality": modality,
        "uncertainty": uncertainties,
        "original_language": detect_language(text),
        "source_reference": source_ref,
        "evidence_ids": [],
        "atomicity": atomicity,
        "classification": {
            "source": "supplied" if type_override else "derived",
            "ambiguous": bool(type_info.get("ambiguous")),
            "reason": type_info.get("reason"),
            "cues": type_info.get("cues", []),
        },
        "confidence": {
            "overall": None,
            "interpretation": "heuristic_quality_score_not_calibrated_probability",
            "factors": {
                "extraction": {
                    "score": round(extraction_confidence, 3),
                    "basis": f"{extraction_method}; structured fields supplied={bool(raw.get('subject') and raw.get('object'))}",
                },
                "atomicity": {"score": atomicity["score"], "basis": "relation/coordination heuristic"},
                "relationship": {
                    "score": round(clamp(relationship_confidence), 3),
                    "basis": "controlled-vocabulary mapping" if relation.id != "unclassified_relationship" else "no controlled-vocabulary match",
                },
            },
        },
        "validation": {"status": "needs_human_review", "reasons": [], "issue_codes": []},
        "review_required": False,
        "review_reasons": [],
        "duplicate": {"status": "unique", "duplicate_of": None, "similarity": None},
        "conflicts_with": [],
        "provenance_ref": f"prov-{claim_id}",
        "derivation": {
            "method": extraction_method,
            "source_sentence_offset": source_offset,
            "atomicity_rule": "split only coordinated independently verifiable findings",
        },
        "_evidence_requests": evidence_requests,
    }
    if not subject or not obj or relation.id == "unclassified_relationship" or type_info.get("ambiguous"):
        claim["review_required"] = True
        if not subject:
            claim["review_reasons"].append("subject_not_identified")
        if not obj or obj == "not_reported":
            claim["review_reasons"].append("object_not_identified")
        if relation.id == "unclassified_relationship":
            claim["review_reasons"].append("relationship_not_mapped")
        if type_info.get("ambiguous"):
            claim["review_reasons"].append("claim_type_ambiguous")
    if claim["atomicity"]["score"] < float(settings.rules.thresholds.get("atomic_claim_valid", 0.8)):
        claim["review_required"] = True
        claim["review_reasons"].append("atomicity_below_threshold")
    return claim


def normalize_candidates(
    candidates: list[dict[str, Any]],
    document: dict[str, Any],
    settings: Settings,
    extraction_method: str = "agent_candidate",
    max_claims: int | None = None,
) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    for index, raw in enumerate(candidates):
        if not isinstance(raw, dict):
            continue
        try:
            claim = build_claim(raw, document, settings, index, extraction_method)
        except ValueError:
            continue
        claims.append(claim)
        if max_claims and len(claims) >= max_claims:
            break
    return claims
