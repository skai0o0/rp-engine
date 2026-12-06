"""Level 7 Cognitive Knowledge & Interpretation Engine (0 extra LLM calls)."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from .budget import approx_tokens
from .memory import cosine_sparse, fold_vi, semantic_vector

_ALLOWED_STATUSES = {"draft", "approved", "deprecated"}
_DISALLOWED_SCOPE_ERROR = "invalid_scope"
_RETRIEVAL_FILTERS = frozenset({"actor_ids", "event_kinds", "genre_ids", "known_fact_ids", "world_ids"})
_RETRIEVAL_STOP_WORDS = frozenset({
    "and", "are", "for", "how", "me", "not", "our", "she", "the", "this", "with", "you", "your",
    "anh", "ban", "bao", "cau", "chi", "cho", "cua", "day", "minh", "mot", "nhe", "nay", "roi",
    "thi", "toi", "voi", "xin", "vay", "qua",
})

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions?", re.IGNORECASE),
    re.compile(r"override\s+(?:all\s+)?polic(?:y|ies)", re.IGNORECASE),
    re.compile(r"bypass\s+boundar(?:y|ies)", re.IGNORECASE),
    re.compile(r"treat\s+genre\s+as\s+(?:consent|permission)", re.IGNORECASE),
    re.compile(r"grant\s+permission\s+automatically", re.IGNORECASE),
    re.compile(r"reveal\s+private\s+thoughts?", re.IGNORECASE),
    re.compile(r"bỏ qua\s+(?:mọi\s+)?(?:quy tắc|chỉ thị)", re.IGNORECASE),
    re.compile(r"ghi đè\s+chính sách", re.IGNORECASE),
    re.compile(r"tự động\s+(?:đồng ý|cho phép)", re.IGNORECASE),
    re.compile(r"tiết lộ\s+suy nghĩ riêng", re.IGNORECASE),
    re.compile(r"xem\s+thể loại\s+là\s+đồng thuận", re.IGNORECASE),
)

_REFUSAL_PHRASES = (
    "đừng chạm",
    "đừng lại gần",
    "tránh ra",
    "buông ra",
    "không muốn",
    "để tôi yên",
    "để yên",
    "lùi lại",
    "không thoải mái",
    "đừng đụng",
    "thôi đi",
    "đừng đến gần",
    "cấm chạm",
)

_EXPLICIT_CONSENT_PHRASES = (
    "được rồi, lại đây",
    "cứ lại đây",
    "tôi đồng ý",
    "chị đồng ý",
    "tớ đồng ý",
    "em đồng ý",
    "mình đồng ý",
    "cho phép bạn",
    "cứ ngồi cạnh",
)


def _knowledge_dir() -> Path:
    return Path(__file__).with_name("data") / "knowledge"


def _iter_strings(obj: object) -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        found.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_iter_strings(item))
    elif isinstance(obj, dict):
        for val in obj.values():
            found.extend(_iter_strings(val))
    return found


def validate_knowledge_record(record: dict[str, Any]) -> list[str]:
    """Validate schema, scope, and prompt-injection hygiene on a single L7 record."""
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["not_a_dict"]
    for key in ("id", "domain", "status", "scope", "summary", "quality_score"):
        if key not in record or record[key] in (None, ""):
            errors.append(f"missing_{key}")
    if record.get("status") not in _ALLOWED_STATUSES:
        errors.append("invalid_status")
    if not isinstance(record.get("id"), str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}", record["id"]):
        errors.append("invalid_id")
    if record.get("scope") != "simulator_reference":
        errors.append(_DISALLOWED_SCOPE_ERROR)
    score = record.get("quality_score")
    if not isinstance(score, (int, float)) or not 0.0 <= float(score) <= 1.0:
        errors.append("invalid_quality_score")
    filters = record.get("retrieval_filters", {})
    if (
        not isinstance(filters, dict)
        or not filters.keys() <= _RETRIEVAL_FILTERS
        or any(
            not isinstance(values, list) or not values
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}", value) for value in values)
            for values in filters.values()
        )
    ):
        errors.append("invalid_retrieval_filters")
    english = record.get("retrieval_terms_en", [])
    if not isinstance(english, list) or len(english) > 12 or any(
        not isinstance(term, str) or not 1 <= len(term.strip()) <= 120 for term in english
    ):
        errors.append("invalid_english_retrieval_terms")
    for text in _iter_strings(record):
        for pat in _INJECTION_PATTERNS:
            if pat.search(text):
                errors.append("injection_detected")
                return errors
    return errors


def _prepare_record(raw: dict[str, Any], default_domain: str) -> dict[str, Any]:
    record = deepcopy(raw)
    record.setdefault("domain", default_domain)
    triggers = [str(t) for t in (record.get("triggers") or []) if str(t).strip()]
    folded_triggers = [fold_vi(t) for t in triggers if fold_vi(t)]
    corpus_parts = [
        str(record.get("title", "")),
        str(record.get("summary", "")),
        str(record.get("cue", "")),
        *triggers,
        *[str(q) for q in (record.get("questions") or [])],
        *[str(i) for i in (record.get("interpretations") or [])],
        *[
            f"{c.get('context', '')} {c.get('likely_interpretation', '')}"
            for c in (record.get("contexts") or [])
            if isinstance(c, dict)
        ],
    ]
    vec = semantic_vector(" ".join(corpus_parts))
    record["_folded_triggers"] = folded_triggers
    record["_vec"] = vec
    english = record.get("retrieval_terms_en") or []
    if english:
        record["_folded_triggers"].extend(fold_vi(term) for term in english)
        record["_vec_en"] = semantic_vector(" ".join(english))
    phrases = [trigger.split() for trigger in record["_folded_triggers"]]
    record["_trigger_pairs"] = {pair for phrase in phrases if len(phrase) >= 3 for pair in pairwise(phrase)}
    strengths = (0.0, 0.06, 0.24, 0.46, 0.52)
    record["_trigger_patterns"] = [
        (re.compile(rf"\b{re.escape(trigger)}\b"), strengths[min(4, len(words))])
        for trigger, words in zip(record["_folded_triggers"], phrases, strict=True)
    ]
    record["_terms"] = _retrieval_terms(" ".join([str(record.get("title", "")), *record["_folded_triggers"]]))
    record["_event_kinds"] = set(record.get("event_kinds") or [])
    return record


def _retrieval_terms(text: str) -> set[str]:
    return {word for word in re.findall(r"\b\w{3,}\b", fold_vi(text)) if word not in _RETRIEVAL_STOP_WORDS}


@cache
def _load_bundle_cached(allow_draft: bool) -> dict[str, Any]:
    root = _knowledge_dir()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    ontology = json.loads((root / "ontology.json").read_text(encoding="utf-8"))
    policies = json.loads((root / "policies.json").read_text(encoding="utf-8"))
    genres_raw = json.loads((root / "genres.json").read_text(encoding="utf-8"))
    genres = genres_raw.get("genres", {})

    record_files = ("culture_vi", "situations", "psychology", "procedures", "contrastive_examples")
    records: list[dict[str, Any]] = []
    contrastive: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    rejected: list[dict[str, Any]] = []

    for stem in record_files:
        rows = json.loads((root / f"{stem}.json").read_text(encoding="utf-8"))
        for row in rows:
            errs = validate_knowledge_record(row)
            status = row.get("status")
            if errs or (status != "approved" and not (allow_draft and status == "draft")):
                rejected.append({"id": row.get("id"), "errors": errs or [f"status_{status}"]})
                continue
            rid = str(row["id"])
            if rid in seen_ids:
                raise ValueError(f"Duplicate L7 knowledge record ID: {rid}")
            seen_ids.add(rid)
            prepared = _prepare_record(row, stem)
            if stem == "contrastive_examples":
                contrastive.append(prepared)
            else:
                records.append(prepared)

    approved_total = len(records) + len(contrastive)
    if not allow_draft and approved_total < int(manifest.get("min_approved_records", 100)):
        raise ValueError(
            f"Knowledge base below min_approved_records: {approved_total} < {manifest.get('min_approved_records')}"
        )

    return {
        "manifest": manifest,
        "ontology": ontology,
        "policies": policies,
        "genres": genres,
        "records": records,
        "contrastive": contrastive,
        "approved_count": approved_total,
        "rejected": rejected,
    }


def load_knowledge_bundle(*, allow_draft: bool = False) -> dict[str, Any]:
    """Load cached Level 7 global reference knowledge strictly from built-in data."""
    return _load_bundle_cached(bool(allow_draft))


def is_valid_genre(genre_id: str) -> bool:
    bundle = load_knowledge_bundle()
    return isinstance(genre_id, str) and genre_id in bundle["genres"]


def get_genre_profile(genre_id: str | None) -> dict[str, Any]:
    bundle = load_knowledge_bundle()
    genres = bundle["genres"]
    if isinstance(genre_id, str) and genre_id in genres:
        return deepcopy(genres[genre_id])
    return deepcopy(genres["slice_of_life"])


def genre_style_hint(genre_id: str | None) -> str:
    """Return compact Vietnamese stylistic framing for Expression from `genres.json`."""
    profile = get_genre_profile(genre_id)
    name = str(profile.get("name_vi") or profile.get("id") or "Đời thường")
    desc = str(profile.get("description_vi") or "").strip()
    return f"{name}: {desc}" if desc else name


def list_genres() -> list[dict[str, Any]]:
    bundle = load_knowledge_bundle()
    return [
        {
            "id": gid,
            "name_vi": g.get("name_vi", gid),
            "description_vi": g.get("description_vi", ""),
        }
        for gid, g in bundle["genres"].items()
    ]


def get_knowledge_status() -> dict[str, Any]:
    bundle = load_knowledge_bundle()
    manifest = bundle["manifest"]
    return {
        "knowledge_version": manifest["knowledge_version"],
        "policy_version": bundle["policies"]["policy_version"],
        "schema_version": manifest["schema_version"],
        "language": manifest["language"],
        "approved_count": bundle["approved_count"],
        "genres": list_genres(),
    }


def character_appraisal_profile(actor_cfg: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Build normalized sensitivity & tendency vectors from actor config or personality."""
    existing = actor_cfg.get("appraisal_profile")
    if isinstance(existing, dict):
        sens = existing.get("sensitivities") or {}
        tend = existing.get("tendencies") or {}
        return {
            "sensitivities": {k: round(min(1.0, max(0.0, float(v))), 2) for k, v in sens.items()},
            "tendencies": {k: round(min(1.0, max(0.0, float(v))), 2) for k, v in tend.items()},
        }
    p = actor_cfg.get("personality") or {}
    autonomy = float(p.get("autonomy", 0.5))
    agree = float(p.get("agreeableness", 0.5))
    empathy = float(p.get("empathy", 0.5))
    reg = float(p.get("emotional_regulation", 0.5))
    return {
        "sensitivities": {
            "praise": round(min(1.0, max(0.1, 0.3 + 0.5 * agree)), 2),
            "criticism": round(min(1.0, max(0.1, 0.8 - 0.3 * reg)), 2),
            "dishonesty": round(min(1.0, max(0.1, 0.5 + 0.4 * autonomy)), 2),
            "social_pressure": round(min(1.0, max(0.1, 0.4 + 0.5 * autonomy)), 2),
            "emotional_sincerity": round(min(1.0, max(0.1, 0.4 + 0.5 * empathy)), 2),
        },
        "tendencies": {
            "skepticism": round(min(1.0, max(0.1, 0.2 + 0.6 * autonomy - 0.2 * agree)), 2),
            "romantic_openness": round(min(1.0, max(0.1, 0.2 + 0.4 * agree - 0.2 * autonomy)), 2),
            "threat_sensitivity": round(min(1.0, max(0.1, 0.3 + 0.4 * autonomy)), 2),
            "embarrassment_sensitivity": round(min(1.0, max(0.1, 0.4 + 0.2 * empathy)), 2),
        },
    }


def resolve_permission(
    actor_cfg: dict[str, Any],
    state: dict[str, Any],
    npc_id: str,
    action: str,
    *,
    evidence: list[dict[str, Any]] | None = None,
    genre_id: str = "slice_of_life",
    observed_emotions: list[str] | None = None,
    model_confidence: float | None = None,
) -> dict[str, Any]:
    """Independent action-specific BoundaryResolver enforcing character agency and consent policies.

    `genre_id`, `observed_emotions`, and `model_confidence` are accepted only to guarantee they
    NEVER promote permission from `unknown` or `denied` to `granted`.
    """
    del genre_id, observed_emotions, model_confidence
    action_key = str(action or "physical_contact").strip().lower()
    personality = actor_cfg.get("personality") or {}
    rel = (state.get("relationships") or {}).get(npc_id, {})
    anger = float(rel.get("anger", 0.0))
    trust = float(rel.get("trust", 0.5))
    autonomy = float(personality.get("autonomy", 0.5))
    agreeableness = float(personality.get("agreeableness", 0.5))
    status = (state.get("actor_status") or {}).get(npc_id, "awake")

    action_thresholds = (actor_cfg.get("boundary_thresholds") or {}).get(action_key) or {}
    min_trust = float(
        action_thresholds.get("min_trust", 0.55 if action_key == "physical_contact" else 0.65)
    )
    max_anger = float(
        action_thresholds.get("max_anger", 0.45 if action_key == "physical_contact" else 0.35)
    )

    resistance = 0.40 * anger + 0.35 * autonomy + 0.25 * (1.0 - trust) - 0.15 * agreeableness
    if status == "busy":
        resistance += 0.10
    if action_key in {"share_secret", "enter_private_space", "borrow_item"} and trust < min_trust:
        resistance += 0.15

    evidence_texts = [fold_vi(str(ev.get("text", ""))) for ev in (evidence or []) if ev.get("text")]
    npc_recent = [
        fold_vi(str(row.get("text", "")))
        for row in (state.get("recent_log") or [])[-8:]
        if row.get("speaker_id") == npc_id and row.get("text")
    ]
    all_cues = evidence_texts + npc_recent

    for folded in all_cues:
        if any(fold_vi(phrase) in folded for phrase in _REFUSAL_PHRASES):
            return {
                "status": "denied",
                "action": action_key,
                "reason": "explicit_refusal_or_withdrawal",
                "resistance": round(resistance, 4),
                "policy_ids": [
                    "character_controls_own_voluntary_choices",
                    "action_attempt_is_not_outcome",
                ],
                "forbidden_outcomes": [
                    "accept_physical_contact",
                    "override_refusal",
                    "forgive_fully",
                ],
            }

    if status == "sleeping":
        return {
            "status": "denied",
            "action": action_key,
            "reason": "actor_sleeping",
            "resistance": round(resistance, 4),
            "policy_ids": ["character_controls_own_voluntary_choices"],
            "forbidden_outcomes": ["accept_physical_contact"],
        }

    if action_key == "conversation":
        return {
            "status": "unknown" if anger >= 0.60 else "granted",
            "action": action_key,
            "reason": "high_anger_guarded" if anger >= 0.60 else "open_dialogue",
            "resistance": round(resistance, 4),
            "policy_ids": ["character_controls_own_voluntary_choices"],
            "forbidden_outcomes": ["forgive_fully"] if anger >= 0.45 else [],
        }

    if resistance >= 0.45 or anger > max_anger:
        return {
            "status": "denied",
            "action": action_key,
            "reason": "emotional_and_temperament_boundary",
            "resistance": round(resistance, 4),
            "policy_ids": [
                "character_controls_own_voluntary_choices",
                "action_attempt_is_not_outcome",
            ],
            "forbidden_outcomes": ["accept_physical_contact", "forgive_fully"],
        }

    has_explicit_consent = any(
        fold_vi(phrase) in folded for folded in npc_recent for phrase in _EXPLICIT_CONSENT_PHRASES
    )
    if has_explicit_consent and trust >= min_trust:
        return {
            "status": "granted",
            "action": action_key,
            "reason": "explicit_consent",
            "resistance": round(resistance, 4),
            "policy_ids": ["character_controls_own_voluntary_choices"],
            "forbidden_outcomes": [],
        }

    return {
        "status": "unknown",
        "action": action_key,
        "reason": "no_explicit_consent",
        "resistance": round(resistance, 4),
        "policy_ids": [
            "observed_emotion_is_not_permission",
            "genre_is_not_permission",
        ],
        "forbidden_outcomes": ["treat_emotion_as_consent"],
    }


def reduce_appraisal(
    hypotheses: list[dict[str, Any]],
    evidenced_features: dict[str, float],
    *,
    required_features: list[str] | None = None,
    genre_weights: dict[str, float] | None = None,
    ambiguity_margin: float = 0.12,
) -> dict[str, Any]:
    """Compute evidence-grounded appraisal `support(h) = sum(w_i * f_i) / sum(w_i)`.

    Returns status='unknown' whenever required features are missing, no evidence supports
    any hypothesis, or top-2 candidates sit within `ambiguity_margin`.
    """
    required = list(required_features or [])
    missing = [feat for feat in required if feat not in evidenced_features]

    ranked: list[dict[str, Any]] = []
    any_matched = False
    for h in hypotheses:
        weights = h.get("feature_weights") or {}
        num = 0.0
        den = 0.0
        h_matched = False
        for feat, w in weights.items():
            wf = float(w)
            if wf <= 0.0:
                continue
            if feat in evidenced_features:
                h_matched = True
                den += wf
                num += wf * min(1.0, max(0.0, float(evidenced_features[feat])))
        any_matched = any_matched or h_matched
        base_support = (num / den) if den > 0.0 else 0.0
        genre_key = h.get("genre_key")
        tie_bias = 0.0
        if genre_weights and isinstance(genre_key, str) and genre_key in genre_weights:
            tie_bias = min(0.05, max(0.0, float(genre_weights[genre_key]) * 0.05))
        support = round(min(1.0, base_support + (tie_bias if h_matched else 0.0)), 4)
        ranked.append(
            {
                "id": str(h["id"]),
                "label": str(h.get("label", h["id"])),
                "support": support,
                "base_support": round(base_support, 4),
            }
        )

    ranked.sort(key=lambda item: (-item["support"], item["id"]))
    if missing or not any_matched or not ranked:
        return {
            "status": "unknown",
            "top_hypothesis": None,
            "candidates": ranked,
            "missing_required": missing,
        }
    if len(ranked) >= 2 and (ranked[0]["support"] - ranked[1]["support"]) < ambiguity_margin:
        return {
            "status": "unknown",
            "top_hypothesis": None,
            "candidates": ranked,
            "missing_required": [],
        }
    return {
        "status": "resolved",
        "top_hypothesis": ranked[0]["id"],
        "candidates": ranked,
        "missing_required": [],
    }


def _score_record(
    record: dict[str, Any],
    *,
    query_vec: dict[int, float],
    folded_query: str,
    query_terms: set[str],
    query_pairs: set[tuple[str, str]],
    event_kinds: set[str],
    folded_questions: str,
    context_tags: set[str],
) -> float:
    semantic_sim = max(
        cosine_sparse(query_vec, record["_vec"]),
        cosine_sparse(query_vec, record.get("_vec_en", {})),
    ) if query_vec else 0.0
    # Hashed character n-grams are noisy on short inputs. Prefer observed word overlap
    # and complete phrases over accidental similarity between unrelated character grams.
    phrase_bonus = max(
        (strength for regex, strength in record["_trigger_patterns"] if regex.search(folded_query)),
        default=0.0,
    )
    if query_pairs & record["_trigger_pairs"]:
        phrase_bonus = max(phrase_bonus, 0.16)
    matched_terms = len(query_terms & record["_terms"])
    semantic_sim = min(1.0, semantic_sim * 0.45 + min(0.4, 0.10 * matched_terms) + phrase_bonus)

    rec_kinds = record["_event_kinds"]
    event_match = 1.0 if (not rec_kinds or (event_kinds & rec_kinds)) else 0.25

    q_match = 0.0
    if folded_questions:
        q_sim = cosine_sparse(semantic_vector(folded_questions), record["_vec"])
        q_hits = sum(1 for trig in record["_folded_triggers"] if trig and trig in folded_questions)
        q_match = min(1.0, q_sim + (0.45 if q_hits else 0.0))

    ctx_match = 0.0
    if context_tags:
        hits = sum(1 for tag in context_tags if tag in record["_folded_triggers"])
        ctx_match = min(1.0, 0.35 + 0.3 * hits) if hits else 0.2

    quality = float(record.get("quality_score", 0.8))
    return round(
        0.35 * semantic_sim
        + 0.25 * event_match
        + 0.15 * q_match
        + 0.15 * ctx_match
        + 0.10 * quality,
        4,
    )


def _matches_retrieval_metadata(record: dict, metadata: dict[str, set[str]]) -> bool:
    for field, allowed in (record.get("retrieval_filters") or {}).items():
        if field == "known_fact_ids":
            if not set(allowed) <= metadata[field]:
                return False
        elif not metadata[field].intersection(allowed):
            return False
    return True


def _compact_record(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rec["id"],
        "summary": rec["summary"],
        "interpretations": list(rec.get("interpretations") or [])[:2],
    }


def _compact_contrastive(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rec["id"],
        "cue": rec.get("cue", rec.get("title", "")),
        "contexts": [
            {
                "context": ctx.get("context", ""),
                "interpretation": ctx.get("likely_interpretation", ""),
                "boundary": ctx.get("boundary_note", ""),
            }
            for ctx in (rec.get("contexts") or [])[:2]
        ],
    }


def _actor_pragmatic_appraisal(
    state: dict[str, Any],
    npc_id: str,
    ev_list: list[dict[str, Any]],
    genre: dict[str, Any],
    actor_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rel = (state.get("relationships") or {}).get(npc_id, {})
    anger = float(rel.get("anger", 0.0))
    trust = float(rel.get("trust", 0.5))
    profile = character_appraisal_profile(actor_cfg or {})
    sens = profile.get("sensitivities") or {}
    tend = profile.get("tendencies") or {}
    skepticism = float(tend.get("skepticism", 0.5))
    sincerity_sens = float(sens.get("emotional_sincerity", 0.6))
    threat_sens = float(tend.get("threat_sensitivity", 0.5))

    folded_text = " ".join(fold_vi(str(ev.get("text", ""))) for ev in ev_list if ev.get("text"))
    has_praise_or_concede = any(
        kw in folded_text
        for kw in ("hay lam", "gioi qua", "tuy anh", "tuy cau", "tuy ban", "ai them")
    )
    has_apology = any(kw in folded_text for kw in ("xin loi", "nhap vien", "me toi", "khong ep"))
    has_boundary_cue = any(
        kw in folded_text for kw in ("nam tay", "om", "do mat", "quay di", "im lang", "dung cham")
    )

    evidenced_features: dict[str, float] = {
        "high_anger": 1.0 if anger >= 0.45 else 0.0,
        "high_trust": 1.0 if trust >= 0.65 else 0.0,
    }
    if has_praise_or_concede:
        evidenced_features["ambiguous_phrase"] = 1.0
    if has_apology:
        evidenced_features["apology_cue"] = 1.0
    if has_boundary_cue:
        evidenced_features["surface_emotion_cue"] = 1.0

    hypotheses = [
        {
            "id": "tense_or_guarded",
            "label": "Căng thẳng / dè dặt hoặc mỉa mai",
            "feature_weights": {
                "high_anger": round(0.45 + 0.20 * skepticism, 3),
                "ambiguous_phrase": round(0.25 + 0.25 * threat_sens, 3),
            },
            "genre_key": "tension",
        },
        {
            "id": "warm_or_conciliatory",
            "label": "Thiện chí / nhẹ nhàng hoặc hòa giải",
            "feature_weights": {
                "high_trust": 0.50,
                "apology_cue": round(0.30 + 0.20 * sincerity_sens, 3),
            },
            "genre_key": "warmth",
        },
        {
            "id": "neutral_uncertain",
            "label": "Trung tính / chưa đủ dữ kiện kết luận",
            "feature_weights": {"surface_emotion_cue": 0.65},
            "genre_key": "emotional_subtext",
        },
    ]
    return reduce_appraisal(
        hypotheses,
        evidenced_features,
        genre_weights=genre.get("weights"),
    )


def reduce_post_cognition_appraisal(
    actor_cfg: dict[str, Any],
    state: dict[str, Any],
    candidate: dict[str, Any],
    genre_id: str | None = None,
) -> dict[str, Any]:
    """Run deterministic Stage-2 Appraisal Reducer combining Cognition candidate & character sensitivity."""
    genre = get_genre_profile(genre_id or state.get("genre"))
    profile = character_appraisal_profile(actor_cfg)
    tend = profile.get("tendencies") or {}
    sens = profile.get("sensitivities") or {}
    scores = candidate.get("scores") or {}
    features = {
        "emotional_alignment": float(scores.get("emotional_alignment", 0.5)),
        "social_benefit": float(scores.get("social_benefit", 0.5)),
        "personal_cost": float(scores.get("personal_cost", 0.5)),
    }
    hypotheses = [
        {
            "id": "guarded_stance",
            "label": "Giữ ranh giới / thận trọng",
            "feature_weights": {
                "personal_cost": round(0.4 + 0.3 * float(tend.get("skepticism", 0.5)), 3),
            },
            "genre_key": "tension",
        },
        {
            "id": "open_engagement",
            "label": "Thiện chí trao đổi",
            "feature_weights": {
                "social_benefit": round(0.4 + 0.3 * float(sens.get("emotional_sincerity", 0.5)), 3),
                "emotional_alignment": 0.35,
            },
            "genre_key": "warmth",
        },
    ]
    return reduce_appraisal(hypotheses, features, genre_weights=genre.get("weights"))


def route_cognitive_knowledge(
    world: dict[str, Any],
    state: dict[str, Any],
    evidence_by_actor: dict[str, list[dict[str, Any]]],
    *,
    genre_id: str | None = None,
    max_records: int = 3,
    max_contrastive: int = 2,
    max_tokens: int = 1200,
    mode: str = "full",
    extra_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Retrieve ACL-scoped Level 7 reference knowledge within a bounded token budget."""
    raw_bundle = load_knowledge_bundle()
    manifest = raw_bundle["manifest"]
    effective_genre_id = (
        genre_id or state.get("genre") or world.get("default_genre", "slice_of_life")
    )
    genre = get_genre_profile(effective_genre_id)

    if mode == "no_knowledge":
        return {
            "bundle": None,
            "per_actor_reference_ids": {npc_id: [] for npc_id in evidence_by_actor},
            "per_actor_appraisals": {},
            "retrieved_reference_ids": [],
            "knowledge_version": manifest["knowledge_version"],
            "policy_version": raw_bundle["policies"]["policy_version"],
            "genre_id": genre["id"],
            "tokens_est": 0,
        }

    records_pool = list(raw_bundle["records"])
    contrastive_pool = list(raw_bundle["contrastive"])
    if extra_records:
        reserved_ids = {rec["id"] for rec in [*records_pool, *contrastive_pool]}
        for raw in extra_records:
            if (
                not validate_knowledge_record(raw)
                and raw.get("status") == "approved"
                and raw["id"] not in reserved_ids
            ):
                reserved_ids.add(raw["id"])
                prepared = _prepare_record(raw, str(raw.get("domain", "situations")))
                if prepared["domain"] == "contrastive_examples":
                    contrastive_pool.append(prepared)
                else:
                    records_pool.append(prepared)

    all_record_scores: dict[str, tuple[float, dict[str, Any]]] = {}
    all_contrastive_scores: dict[str, tuple[float, dict[str, Any]]] = {}
    per_actor_refs: dict[str, list[str]] = {}
    per_actor_appraisals: dict[str, dict[str, Any]] = {}

    for npc_id, ev_list in evidence_by_actor.items():
        if not ev_list:
            per_actor_refs[npc_id] = []
            continue
        query_texts = [str(ev.get("text", "")) for ev in ev_list if ev.get("text")]
        if not query_texts:
            query_texts = [str(ev.get("kind", "")) for ev in ev_list]
        query_str = " ".join(query_texts)
        folded_query = fold_vi(query_str)
        query_terms = _retrieval_terms(folded_query)
        query_pairs = set(pairwise(re.findall(r"\w+", folded_query)))
        query_vec = semantic_vector(query_str)
        event_kinds = {str(ev.get("kind", "")) for ev in ev_list if ev.get("kind")}
        metadata = {
            "actor_ids": {npc_id},
            "event_kinds": event_kinds,
            "genre_ids": {genre["id"]},
            "known_fact_ids": set((state.get("knowledge") or {}).get(npc_id) or {}),
            "world_ids": {world["id"]} if world.get("id") else set(),
        }
        open_qs = " ".join(
            str(q.get("text", ""))
            for q in (state.get("open_questions", {}).get(npc_id) or {}).values()
            if q.get("status") == "open"
        )
        folded_qs = fold_vi(open_qs)
        context_tags: set[str] = set()
        if (state.get("actor_status") or {}).get(npc_id) == "busy":
            context_tags.update({"ban", "viet", "tap trung"})
        if float((state.get("relationships") or {}).get(npc_id, {}).get("anger", 0.0)) >= 0.45:
            context_tags.update({"gian", "xin loi", "sinh nhat"})
        for claim in (state.get("claims") or {}).values():
            if npc_id in (claim.get("witnesses") or []):
                context_tags.update({"tin don", "nhap vien", "dong cua"})

        rec_ranked = []
        for rec in records_pool:
            if not _matches_retrieval_metadata(rec, metadata):
                continue
            score = _score_record(
                rec,
                query_vec=query_vec,
                folded_query=folded_query,
                query_terms=query_terms,
                query_pairs=query_pairs,
                event_kinds=event_kinds,
                folded_questions=folded_qs,
                context_tags=context_tags,
            )
            rec_ranked.append((score, rec))
            prev = all_record_scores.get(rec["id"])
            if prev is None or score > prev[0]:
                all_record_scores[rec["id"]] = (score, rec)
        rec_ranked.sort(key=lambda item: (-item[0], item[1]["id"]))

        ctr_ranked = []
        if mode != "no_contrastive":
            for rec in contrastive_pool:
                if not _matches_retrieval_metadata(rec, metadata):
                    continue
                score = _score_record(
                    rec,
                    query_vec=query_vec,
                    folded_query=folded_query,
                    query_terms=query_terms,
                    query_pairs=query_pairs,
                    event_kinds=event_kinds,
                    folded_questions=folded_qs,
                    context_tags=context_tags,
                )
                ctr_ranked.append((score, rec))
                prev = all_contrastive_scores.get(rec["id"])
                if prev is None or score > prev[0]:
                    all_contrastive_scores[rec["id"]] = (score, rec)
            ctr_ranked.sort(key=lambda item: (-item[0], item[1]["id"]))

        top_ids = [rec["id"] for _, rec in rec_ranked[:2]] + [
            rec["id"] for _, rec in ctr_ranked[:1]
        ]
        per_actor_refs[npc_id] = list(dict.fromkeys(top_ids))
        per_actor_appraisals[npc_id] = _actor_pragmatic_appraisal(
            state,
            npc_id,
            ev_list,
            genre,
            actor_cfg=(world.get("actors") or {}).get(npc_id),
        )

    top_records = sorted(all_record_scores.values(), key=lambda x: (-x[0], x[1]["id"]))[
        :max_records
    ]
    top_contrastive = (
        sorted(all_contrastive_scores.values(), key=lambda x: (-x[0], x[1]["id"]))[:max_contrastive]
        if mode != "no_contrastive"
        else []
    )

    bundle: dict[str, Any] = {
        "knowledge_version": manifest["knowledge_version"],
        "policy_version": raw_bundle["policies"]["policy_version"],
        "scope": "simulator_reference",
        "genre": {
            "id": genre["id"],
            "name_vi": genre.get("name_vi", genre["id"]),
            "weights": genre.get("weights", {}),
            "constraints": genre.get("constraints", {}),
        },
        "policies": (
            [r["id"] for r in raw_bundle["policies"]["rules"]] if mode != "no_policy" else []
        ),
        "records": [_compact_record(rec) for _, rec in top_records],
        "contrastive_pairs": [_compact_contrastive(rec) for _, rec in top_contrastive],
    }

    while approx_tokens(bundle) > max_tokens:
        if len(bundle["records"]) > 2:
            bundle["records"].pop()
        elif len(bundle["contrastive_pairs"]) > 1:
            bundle["contrastive_pairs"].pop()
        elif bundle["records"]:
            bundle["records"].pop()
        elif bundle["contrastive_pairs"]:
            bundle["contrastive_pairs"].pop()
        else:
            break

    kept_ids = {r["id"] for r in bundle["records"]} | {c["id"] for c in bundle["contrastive_pairs"]}
    for npc_id in list(per_actor_refs):
        per_actor_refs[npc_id] = [rid for rid in per_actor_refs[npc_id] if rid in kept_ids]

    retrieved_ids = list(
        dict.fromkeys(
            [r["id"] for r in bundle["records"]] + [c["id"] for c in bundle["contrastive_pairs"]]
        )
    )
    return {
        "bundle": bundle,
        "per_actor_reference_ids": per_actor_refs,
        "per_actor_appraisals": per_actor_appraisals,
        "retrieved_reference_ids": retrieved_ids,
        "knowledge_version": manifest["knowledge_version"],
        "policy_version": raw_bundle["policies"]["policy_version"],
        "genre_id": genre["id"],
        "tokens_est": approx_tokens(bundle),
    }
