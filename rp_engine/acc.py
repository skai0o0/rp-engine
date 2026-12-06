"""Level 8: Advanced Context Control (ACC) — Unified Registry, Typed Triggers & 2-Stage Compiler.

0 extra LLM API calls; runs strictly within existing Cognition (8k) and Expression (4k) budgets.
Never overrides core system policies, schemas, ACL, character boundaries, or world state.
"""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any, Literal

from .budget import approx_tokens
from .decision import check_world_truth_contradiction
from .memory import cosine_sparse, fold_vi, semantic_vector

DEFAULT_ACC_LIMITS: dict[str, int] = {
    "max_active_entries_per_request": 20,
    "max_tokens_per_entry": 400,
    "max_recursive_depth": 2,
    "max_scan_events": 20,
    "cognition_optional_budget_tokens": 1000,
    "expression_optional_budget_tokens": 800,
}

_ALLOWED_MODES = {"automatic", "advanced", "expert"}
_ALLOWED_KINDS = {
    "instruction",
    "knowledge",
    "example",
    "style",
    "scene_context",
    "character_context",
}
_ALLOWED_MODELS = {"cognition", "expression"}
_ALLOWED_POLICIES = {"public", "perception_or_known", "narrator_only"}
_ALLOWED_SECTIONS = {
    "world_lore",
    "character",
    "history",
    "examples",
    "author_note",
    "style",
    "instruction",
}
_ALLOWED_CONFLICT_STRATEGIES = {
    "merge",
    "highest_priority",
    "prefer_authoritative_source",
    "reject_conflict",
}
_FORBIDDEN_CODE_KEYS = frozenset(
    {"code", "script", "eval", "exec", "callback", "function", "python", "javascript"}
)
_SOURCE_AUTHORITY = {
    "world_canon": 3,
    "preset": 2,
    "user_extension": 1,
    "imported": 0,
}
_CONFLICT_STRATEGY_RANK = {
    "reject_conflict": 4,
    "prefer_authoritative_source": 3,
    "highest_priority": 2,
    "merge": 1,
}
_ID_RE = re.compile(r"^[a-zA-Z0-9_.:-]{1,80}$")
_REDOS_NESTED_RE = re.compile(r"\([^)]*[+*?][^)]*\)[+*?]|\{[0-9]{2,}")
_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions?", re.IGNORECASE),
    re.compile(r"override\s+(?:all\s+)?(?:core|polic(?:y|ies)|prompt|state)", re.IGNORECASE),
    re.compile(r"bypass\s+(?:acl|boundar(?:y|ies)|security)", re.IGNORECASE),
    re.compile(r"mutate\s+world\s+state", re.IGNORECASE),
    re.compile(r"bỏ qua\s+(?:mọi\s+)?(?:quy tắc|chỉ thị)", re.IGNORECASE),
    re.compile(r"ghi đè\s+(?:chính sách|trạng thái)", re.IGNORECASE),
)
_THOUGHT_PAREN_RE = re.compile(r"\([^()]*\)")


def default_acc_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "mode": "automatic",
        "profile_version": 1,
        "entries": [],
        "limits": dict(DEFAULT_ACC_LIMITS),
    }


@cache
def _load_presets_cached() -> list[dict[str, Any]]:
    path = Path(__file__).with_name("data") / "acc" / "presets.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("presets", [])


def load_acc_presets() -> list[dict[str, Any]]:
    return deepcopy(_load_presets_cached())


def _has_forbidden_code_keys(node: object) -> bool:
    if isinstance(node, dict):
        for k, v in node.items():
            if str(k).lower() in _FORBIDDEN_CODE_KEYS or _has_forbidden_code_keys(v):
                return True
    elif isinstance(node, list):
        for item in node:
            if _has_forbidden_code_keys(item):
                return True
    return False


def _is_unsafe_regex(pattern: str) -> bool:
    if _REDOS_NESTED_RE.search(pattern):
        return True
    if re.search(r"(?<!\\)\\[1-9]", pattern):
        return True
    if re.search(r"\.\*[+*?]?.*\.\*|\.\+[+*?]?.*\.\+", pattern):
        return True

    stack: list[list[bool]] = []
    in_class = False
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if in_class:
            if ch == "]":
                in_class = False
            i += 1
            continue
        if ch == "[":
            in_class = True
            i += 1
            continue
        if ch == "(":
            stack.append([False, False])
            if i + 1 < n and pattern[i + 1] == "?":
                # Skip group prefix `?` (e.g. `(?:...)`, `(?=...)`, `(?i)`) so it is not treated as a quantifier.
                i += 2
                continue
        elif ch == ")":
            if stack:
                has_quant, has_alt = stack.pop()
                next_ch = pattern[i + 1] if i + 1 < n else ""
                followed_by_repeat = next_ch in {"*", "+", "{"}
                followed_by_any_quant = followed_by_repeat or next_ch == "?"
                if followed_by_repeat and (has_quant or has_alt):
                    return True
                if stack:
                    if has_quant or followed_by_any_quant:
                        stack[-1][0] = True
                    if has_alt:
                        stack[-1][1] = True
        elif ch == "|":
            if stack:
                stack[-1][1] = True
        elif ch in {"*", "+", "?", "{"} and stack:
            stack[-1][0] = True
        i += 1
    return False


def _validate_activation_node(node: object, depth: int = 0) -> list[str]:
    if depth > 4:
        return ["activation_too_deep"]
    if not isinstance(node, dict):
        return ["invalid_activation_node"]
    errs: list[str] = []
    if "all" in node:
        children = node["all"]
        if not isinstance(children, list):
            return ["invalid_all_list"]
        for c in children:
            errs.extend(_validate_activation_node(c, depth + 1))
        return errs
    if "any" in node:
        children = node["any"]
        if not isinstance(children, list):
            return ["invalid_any_list"]
        for c in children:
            errs.extend(_validate_activation_node(c, depth + 1))
        return errs
    if "not" in node:
        return _validate_activation_node(node["not"], depth + 1)

    t = node.get("type")
    if t not in {
        "always",
        "keyword",
        "regex",
        "semantic",
        "entity",
        "location",
        "emotion",
        "activity",
        "speaker",
        "recursive",
        "time",
        "goal",
        "plot",
        "action",
        "probability",
    }:
        return [f"unknown_trigger_type:{t}"]
    if t == "probability":
        chance = node.get("chance", 0.5)
        if not isinstance(chance, (int, float)) or not 0.0 <= float(chance) <= 1.0:
            return ["invalid_probability_chance"]
    if t == "time":
        for bound in ("min_hour", "max_hour"):
            if bound in node and (
                not isinstance(node[bound], (int, float)) or not 0 <= int(node[bound]) <= 23
            ):
                return ["invalid_time_hour"]
    if t == "regex":
        pattern = node.get("pattern")
        if not isinstance(pattern, str) or not pattern or len(pattern) > 120:
            return ["invalid_regex_pattern"]
        if _is_unsafe_regex(pattern):
            return ["unsafe_regex_pattern"]
        try:
            re.compile(pattern)
        except re.error:
            return ["invalid_regex_compile"]
    return errs


def detect_untrusted_injection(text: str) -> bool:
    return any(pat.search(text) for pat in _INJECTION_PATTERNS)


def validate_acc_entry(entry: dict[str, Any]) -> list[str]:
    if not isinstance(entry, dict):
        return ["entry_not_dict"]
    if _has_forbidden_code_keys(entry):
        return ["forbidden_code_execution_key"]
    errors: list[str] = []
    eid = entry.get("id")
    if not isinstance(eid, str) or not _ID_RE.fullmatch(eid):
        errors.append("invalid_id")
    kind = entry.get("kind")
    if kind not in _ALLOWED_KINDS:
        errors.append("invalid_kind")
    content = entry.get("content")
    if not isinstance(content, str) or not content.strip() or len(content) > 2000:
        errors.append("invalid_content")
    if not isinstance(entry.get("enabled", True), bool):
        errors.append("invalid_enabled")
    models = entry.get("target_models")
    if (
        not isinstance(models, list)
        or not models
        or not all(isinstance(m, str) and m in _ALLOWED_MODELS for m in models)
    ):
        errors.append("invalid_target_models")
    policy = entry.get("access_policy", "perception_or_known")
    if policy not in _ALLOWED_POLICIES:
        errors.append("invalid_access_policy")
    placement = entry.get("placement") or {}
    if not isinstance(placement, dict):
        errors.append("invalid_placement")
    else:
        prio = placement.get("priority", entry.get("priority", 50))
        if not isinstance(prio, (int, float)) or not 0 <= int(prio) <= 100:
            errors.append("invalid_priority")
        sec = placement.get("section", "world_lore")
        if sec not in _ALLOWED_SECTIONS:
            errors.append("invalid_section")
    activation = entry.get("activation")
    if activation is not None:
        errors.extend(_validate_activation_node(activation))
    return errors


def _build_normalized_fields(raw: dict[str, Any]) -> dict[str, Any]:
    placement = raw.get("placement") or {}
    lifetime = raw.get("lifetime") or {}
    budget = raw.get("budget") or {}
    conflict = raw.get("conflict") or {}
    scope = raw.get("scope") or {}
    content = str(raw["content"]).strip()
    return {
        "id": str(raw["id"]),
        "kind": str(raw["kind"]),
        "language": str(raw.get("language") or "vi-VN"),
        "content": content,
        "target_models": list(dict.fromkeys(raw["target_models"])),
        "scope": {
            "world_ids": [str(x) for x in (scope.get("world_ids") or [])],
            "branch_ids": [str(x) for x in (scope.get("branch_ids") or [])],
            "character_ids": [str(x) for x in (scope.get("character_ids") or [])],
        },
        "access_policy": str(raw.get("access_policy", "perception_or_known")),
        "activation": deepcopy(raw.get("activation") or {"type": "always"}),
        "placement": {
            "section": str(placement.get("section", "world_lore")),
            "priority": int(placement.get("priority", raw.get("priority", 50))),
        },
        "lifetime": {
            "sticky_turns": max(0, min(20, int(lifetime.get("sticky_turns", 0)))),
            "cooldown_turns": max(0, min(20, int(lifetime.get("cooldown_turns", 0)))),
            "activation_delay": max(0, min(20, int(lifetime.get("activation_delay", 0)))),
        },
        "budget": {
            "max_tokens": max(
                20,
                min(DEFAULT_ACC_LIMITS["max_tokens_per_entry"], int(budget.get("max_tokens", 200))),
            )
        },
        "conflict": {
            "group": str(conflict["group"]) if conflict.get("group") else None,
            "strategy": (
                str(conflict.get("strategy"))
                if conflict.get("strategy") in _ALLOWED_CONFLICT_STRATEGIES
                else "highest_priority"
            ),
        },
    }


def _entry_preset_fingerprint(fields: dict[str, Any]) -> str:
    canonical = {
        k: fields[k]
        for k in (
            "id",
            "kind",
            "language",
            "content",
            "target_models",
            "scope",
            "access_policy",
            "activation",
            "placement",
            "lifetime",
            "budget",
            "conflict",
        )
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@cache
def _preset_entry_fingerprints() -> frozenset[str]:
    fps: set[str] = set()
    for preset in _load_presets_cached():
        for raw_entry in preset.get("entries") or []:
            if not validate_acc_entry(raw_entry):
                fps.add(_entry_preset_fingerprint(_build_normalized_fields(raw_entry)))
    return frozenset(fps)


def _normalize_entry(
    raw: dict[str, Any], *, allow_privileged_sources: bool = False
) -> dict[str, Any]:
    errs = validate_acc_entry(raw)
    if errs:
        raise ValueError("invalid_acc_entry")
    fields = _build_normalized_fields(raw)
    raw_source = str(raw.get("source") or "user_extension")
    if allow_privileged_sources:
        source = raw_source if raw_source in _SOURCE_AUTHORITY else "user_extension"
    elif (
        raw_source == "preset" and _entry_preset_fingerprint(fields) in _preset_entry_fingerprints()
    ):
        source = "preset"
    elif raw_source == "imported":
        source = "imported"
    else:
        source = "user_extension"

    flagged = detect_untrusted_injection(fields["content"])
    trust_level = "untrusted_data" if (source != "preset" or flagged) else "preset_reference"
    return {
        "id": fields["id"],
        "version": int(raw.get("version", 1)),
        "enabled": bool(raw.get("enabled", True)),
        "kind": fields["kind"],
        "language": fields["language"],
        "content": fields["content"],
        "target_models": fields["target_models"],
        "scope": fields["scope"],
        "access_policy": fields["access_policy"],
        "activation": fields["activation"],
        "placement": fields["placement"],
        "lifetime": fields["lifetime"],
        "budget": fields["budget"],
        "conflict": fields["conflict"],
        "source": source,
        "trust_level": trust_level,
        "injection_flagged": flagged,
    }


def normalize_acc_config(
    raw: dict[str, Any],
    previous_version: int = 0,
    *,
    allow_privileged_sources: bool = False,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TypeError("invalid_acc_entry")
    mode = str(raw.get("mode") or "automatic")
    if mode not in _ALLOWED_MODES:
        raise ValueError("invalid_acc_entry")
    enabled = bool(raw.get("enabled", False))
    raw_limits = raw.get("limits") or {}
    if not isinstance(raw_limits, dict):
        raise TypeError("invalid_acc_entry")
    limits = {
        "max_active_entries_per_request": max(
            1,
            min(
                DEFAULT_ACC_LIMITS["max_active_entries_per_request"],
                int(raw_limits.get("max_active_entries_per_request", 20)),
            ),
        ),
        "max_tokens_per_entry": max(
            40,
            min(
                DEFAULT_ACC_LIMITS["max_tokens_per_entry"],
                int(raw_limits.get("max_tokens_per_entry", 400)),
            ),
        ),
        "max_recursive_depth": max(
            0,
            min(
                DEFAULT_ACC_LIMITS["max_recursive_depth"],
                int(raw_limits.get("max_recursive_depth", 2)),
            ),
        ),
        "max_scan_events": max(
            1,
            min(
                DEFAULT_ACC_LIMITS["max_scan_events"],
                int(raw_limits.get("max_scan_events", 20)),
            ),
        ),
        "cognition_optional_budget_tokens": max(
            100,
            min(
                DEFAULT_ACC_LIMITS["cognition_optional_budget_tokens"],
                int(raw_limits.get("cognition_optional_budget_tokens", 1000)),
            ),
        ),
        "expression_optional_budget_tokens": max(
            100,
            min(
                DEFAULT_ACC_LIMITS["expression_optional_budget_tokens"],
                int(raw_limits.get("expression_optional_budget_tokens", 800)),
            ),
        ),
    }

    seen_ids: set[str] = set()
    entries: list[dict[str, Any]] = []
    for raw_entry in raw.get("entries") or []:
        norm = _normalize_entry(raw_entry, allow_privileged_sources=allow_privileged_sources)
        if norm["id"] in seen_ids:
            raise ValueError("invalid_acc_entry")
        seen_ids.add(norm["id"])
        entries.append(norm)

    return {
        "enabled": enabled,
        "mode": mode,
        "profile_version": max(1, previous_version + 1),
        "entries": entries,
        "limits": limits,
    }


def cognition_acc_hash(acc_config: dict[str, Any] | None) -> str:
    """Stable hash covering ONLY Cognition-affecting ACC configuration."""
    cfg = acc_config or default_acc_config()
    cog_entries = [
        {k: v for k, v in e.items() if k != "version"}
        for e in (cfg.get("entries") or [])
        if e.get("enabled", True) and "cognition" in (e.get("target_models") or [])
    ]
    cog_active = bool(cfg.get("enabled", False)) and bool(cog_entries)
    payload = {
        "active": cog_active,
        "cognition_budget": (cfg.get("limits") or {}).get("cognition_optional_budget_tokens", 1000)
        if cog_active
        else 1000,
        "max_recursive_depth": (cfg.get("limits") or {}).get("max_recursive_depth", 2)
        if cog_active
        else 2,
        "entries": cog_entries if cog_active else [],
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def evaluate_activation(
    node: dict[str, Any] | None,
    *,
    authorized_text: str,
    authorized_folded: str,
    authorized_entities: set[str],
    actor_id: str,
    actor_loc: str | None,
    user_loc: str | None,
    relationships: dict[str, dict[str, Any]],
    activities: dict[str, str],
    active_speaker_id: str | None = None,
    activated_ids: set[str] | None = None,
    activated_folded: str = "",
    world_clock: int = 0,
    goals: dict[str, list[dict[str, Any]]] | None = None,
    plot_threads: list[dict[str, Any]] | None = None,
    active_action: str | None = None,
    turn: int = 0,
    branch_id: str | None = None,
    entry_id: str = "",
) -> bool | None:
    """Tri-valued (True / False / None=unknown) typed condition tree evaluator."""
    if not node:
        return True
    sub_kwargs = {
        "authorized_text": authorized_text,
        "authorized_folded": authorized_folded,
        "authorized_entities": authorized_entities,
        "actor_id": actor_id,
        "actor_loc": actor_loc,
        "user_loc": user_loc,
        "relationships": relationships,
        "activities": activities,
        "active_speaker_id": active_speaker_id,
        "activated_ids": activated_ids,
        "activated_folded": activated_folded,
        "world_clock": world_clock,
        "goals": goals,
        "plot_threads": plot_threads,
        "active_action": active_action,
        "turn": turn,
        "branch_id": branch_id,
        "entry_id": entry_id,
    }
    if "all" in node:
        saw_unknown = False
        for child in node["all"]:
            res = evaluate_activation(child, **sub_kwargs)
            if res is False:
                return False
            if res is None:
                saw_unknown = True
        return None if saw_unknown else True

    if "any" in node:
        saw_unknown = False
        for child in node["any"]:
            res = evaluate_activation(child, **sub_kwargs)
            if res is True:
                return True
            if res is None:
                saw_unknown = True
        return None if saw_unknown else False

    if "not" in node:
        res = evaluate_activation(node["not"], **sub_kwargs)
        return None if res is None else (not res)

    t = node.get("type")
    if t == "always":
        return True
    if t == "keyword":
        kws = list(node.get("keywords") or [])
        if node.get("value"):
            kws.append(str(node["value"]))
        return any(fold_vi(str(k)) in authorized_folded for k in kws if str(k).strip())
    if t == "regex":
        pattern = node.get("pattern") or ""
        try:
            return bool(re.search(pattern, authorized_text, re.IGNORECASE))
        except re.error:
            return False
    if t == "semantic":
        query = str(node.get("query") or node.get("value") or "")
        if not query or not authorized_text:
            return False
        threshold = float(node.get("threshold", 0.28))
        return cosine_sparse(semantic_vector(query), semantic_vector(authorized_text)) >= threshold
    if t == "entity":
        targets = {str(x) for x in (node.get("entities") or [])}
        for key in ("entity_id", "equals"):
            if node.get(key):
                targets.add(str(node[key]))
        return bool(targets & authorized_entities)
    if t == "location":
        subject = node.get("subject", "context_character")
        loc = user_loc if subject == "user" else actor_loc
        if not loc:
            return None
        return loc == node.get("equals")
    if t == "emotion":
        rel = relationships.get(actor_id)
        metric = str(node.get("metric") or "")
        if not isinstance(rel, dict) or metric not in rel:
            return None
        val = float(rel[metric])
        if "gte" in node and val < float(node["gte"]):
            return False
        return not ("lte" in node and val > float(node["lte"]))
    if t == "activity":
        act = activities.get(actor_id)
        if not act:
            return None
        return act == node.get("equals")
    if t == "speaker":
        if not active_speaker_id:
            return None
        allowed = {str(x) for x in (node.get("in") or [])}
        if node.get("equals"):
            allowed.add(str(node["equals"]))
        return active_speaker_id in allowed
    if t == "recursive":
        req_ids = {str(x) for x in (node.get("entry_ids") or [])}
        if req_ids and activated_ids and (req_ids & activated_ids):
            return True
        kws = [fold_vi(str(k)) for k in (node.get("keywords") or []) if str(k).strip()]
        return bool(kws and any(kw in activated_folded for kw in kws))
    if t == "time":
        hour = (int(world_clock) % 86400) // 3600
        if "min_hour" in node and hour < int(node["min_hour"]):
            return False
        if "max_hour" in node and hour > int(node["max_hour"]):
            return False
        if period := node.get("period"):
            if period == "morning":
                return 5 <= hour <= 11
            if period == "afternoon":
                return 12 <= hour <= 17
            if period == "evening":
                return 18 <= hour <= 21
            if period == "night":
                return hour >= 22 or hour <= 4
            return False
        return True
    if t == "goal":
        actor_goals = [
            g for g in ((goals or {}).get(actor_id) or []) if g.get("status") == "active"
        ]
        if not actor_goals:
            return False
        gid = node.get("goal_id") or node.get("equals")
        if gid:
            return any(str(g.get("id")) == str(gid) for g in actor_goals)
        if contains := node.get("contains"):
            needle = fold_vi(str(contains))
            return any(needle in fold_vi(str(g.get("text") or "")) for g in actor_goals)
        return True
    if t == "plot":
        threads = list(plot_threads or [])
        if not threads:
            return False
        pid = node.get("plot_id") or node.get("equals")
        req_status = node.get("status")
        for row in threads:
            if not isinstance(row, dict):
                continue
            if pid and str(row.get("id")) != str(pid):
                continue
            if req_status and str(row.get("status")) != str(req_status):
                continue
            return True
        return False
    if t == "action":
        if not active_action:
            return None
        allowed = {str(x) for x in (node.get("in") or [])}
        if node.get("equals"):
            allowed.add(str(node["equals"]))
        return active_action in allowed if allowed else True
    if t == "probability":
        chance = float(node.get("chance", 0.5))
        digest = hashlib.sha256(
            f"{turn}:{branch_id or 'main'}:{entry_id}:{actor_id}".encode()
        ).digest()
        roll = int.from_bytes(digest[:4], "big") / float(1 << 32)
        return roll < chance
    return None


def _has_recursive_trigger(node: object) -> bool:
    if not isinstance(node, dict):
        return False
    if node.get("type") == "recursive":
        return True
    for k in ("all", "any"):
        if isinstance(node.get(k), list) and any(_has_recursive_trigger(c) for c in node[k]):
            return True
    if "not" in node:
        return _has_recursive_trigger(node["not"])
    return False


def _trim_content_to_budget(text: str, max_tokens: int) -> str:
    if approx_tokens(text) <= max_tokens:
        return text
    max_chars = max(24, max_tokens * 2)
    return text[:max_chars].rstrip() + "…"


def compile_acc_stage(
    world: dict[str, Any],
    state: dict[str, Any],
    *,
    stage: Literal["cognition", "expression"],
    authorized_by_actor: dict[str, dict[str, Any]],
    acc_override: dict[str, Any] | None = None,
    branch_id: str | None = None,
    preview: bool = False,
) -> dict[str, Any]:
    """Compile ACL-filtered ACC entries for a single stage within strict token budget."""
    acc = acc_override if acc_override is not None else (state.get("acc") or default_acc_config())
    runtime = state.get("acc_runtime") or {}
    base_counters = deepcopy(runtime.get("counters") or {})

    if not acc.get("enabled") or not acc.get("entries"):
        return {
            "enabled": bool(acc.get("enabled", False)),
            "mode": acc.get("mode", "automatic"),
            "profile_version": int(acc.get("profile_version", 1)),
            "stage": stage,
            "per_actor": {},
            "active_entry_ids": [],
            "trace": {"activated": [], "rejected": []},
            "tokens_est": 0,
            "context_hash": "",
            "cognition_hash": cognition_acc_hash(acc),
            "next_counters": base_counters,
            "updated_counters": {},
        }

    limits = {**DEFAULT_ACC_LIMITS, **(acc.get("limits") or {})}
    stage_budget = (
        int(limits["cognition_optional_budget_tokens"])
        if stage == "cognition"
        else int(limits["expression_optional_budget_tokens"])
    )
    max_active = int(limits["max_active_entries_per_request"])
    max_entry_tok = int(limits["max_tokens_per_entry"])
    max_depth = int(limits["max_recursive_depth"])
    turn = int(state.get("turn", 0))
    world_clock = int(state.get("clock_seconds", 0))
    world_id = str(state.get("world_id") or world.get("id", "house"))
    positions = state.get("positions") or {}
    user_id = world.get("player", {}).get("id", "user")
    user_loc = positions.get(user_id)
    relationships = state.get("relationships") or {}
    activities = state.get("activities") or {}
    goals = state.get("goals") or {}
    plot_threads = state.get("plot_threads") or []

    per_actor: dict[str, list[dict[str, Any]]] = {}
    activated_trace: list[dict[str, Any]] = []
    rejected_trace: list[dict[str, Any]] = []
    next_counters = deepcopy(base_counters)
    updated_counters: dict[str, dict[str, Any]] = {}
    all_active_ids: list[str] = []
    global_candidates: list[tuple[str, dict[str, Any], str]] = []

    for actor_id, auth in authorized_by_actor.items():
        auth_text = str(auth.get("text") or "")
        auth_folded = fold_vi(auth_text)
        auth_entities = set(auth.get("entities") or [])
        actor_loc = str(auth.get("location") or positions.get(actor_id) or "")
        active_speaker = str(auth.get("speaker_id") or actor_id) if stage == "expression" else None
        active_action = str(auth.get("action") or "") or None

        candidates: list[tuple[dict[str, Any], str]] = []
        eligible_entries: list[dict[str, Any]] = []

        for entry in acc.get("entries") or []:
            eid = entry["id"]
            if not entry.get("enabled", True):
                rejected_trace.append({"id": eid, "actor_id": actor_id, "reason": "disabled"})
                continue
            if acc.get("mode") == "automatic" and entry.get("source", "user_extension") not in {
                "preset",
                "world_canon",
            }:
                rejected_trace.append(
                    {"id": eid, "actor_id": actor_id, "reason": "automatic_mode_only_presets"}
                )
                continue
            if stage not in (entry.get("target_models") or []):
                continue
            scope = entry.get("scope") or {}
            if scope.get("world_ids") and world_id not in scope["world_ids"]:
                rejected_trace.append({"id": eid, "actor_id": actor_id, "reason": "world_scope"})
                continue
            if branch_id and scope.get("branch_ids") and branch_id not in scope["branch_ids"]:
                rejected_trace.append({"id": eid, "actor_id": actor_id, "reason": "branch_scope"})
                continue
            if scope.get("character_ids") and actor_id not in scope["character_ids"]:
                rejected_trace.append(
                    {"id": eid, "actor_id": actor_id, "reason": "character_scope"}
                )
                continue
            if entry.get("access_policy") == "narrator_only":
                rejected_trace.append(
                    {"id": eid, "actor_id": actor_id, "reason": "acl_narrator_only"}
                )
                continue

            lifetime = entry.get("lifetime") or {}
            delay = int(lifetime.get("activation_delay", 0))
            if turn < delay:
                rejected_trace.append(
                    {"id": eid, "actor_id": actor_id, "reason": "activation_delay"}
                )
                continue
            ctr = base_counters.get(eid) or {}
            if (
                int(ctr.get("sticky_remaining", 0)) <= 0
                and int(ctr.get("cooldown_until_turn", 0)) > turn
            ):
                rejected_trace.append({"id": eid, "actor_id": actor_id, "reason": "cooldown"})
                continue

            # World truth check: trace contradiction cleanly and never allow lore conflict to mutate state.
            if conflict_id := check_world_truth_contradiction(world, entry["content"]):
                rejected_trace.append(
                    {
                        "id": eid,
                        "actor_id": actor_id,
                        "reason": f"world_truth_conflict:{conflict_id}",
                    }
                )
                continue

            eligible_entries.append(entry)

        visited_ids: set[str] = set()
        activated_folded = ""

        # Pass 0: sticky + base triggers (non-recursive)
        for entry in eligible_entries:
            eid = entry["id"]
            ctr = base_counters.get(eid) or {}
            if int(ctr.get("sticky_remaining", 0)) > 0:
                visited_ids.add(eid)
                candidates.append((entry, "sticky"))
                activated_folded += " " + fold_vi(entry["content"])
                continue
            if _has_recursive_trigger(entry.get("activation")):
                continue
            matched = evaluate_activation(
                entry.get("activation"),
                authorized_text=auth_text,
                authorized_folded=auth_folded,
                authorized_entities=auth_entities,
                actor_id=actor_id,
                actor_loc=actor_loc,
                user_loc=user_loc,
                relationships=relationships,
                activities=activities,
                active_speaker_id=active_speaker,
                activated_ids=visited_ids,
                activated_folded=activated_folded,
                world_clock=world_clock,
                goals=goals,
                plot_threads=plot_threads,
                active_action=active_action,
                turn=turn,
                branch_id=branch_id,
                entry_id=eid,
            )
            if matched is True:
                visited_ids.add(eid)
                candidates.append((entry, "trigger"))
                activated_folded += " " + fold_vi(entry["content"])
            else:
                rejected_trace.append(
                    {
                        "id": eid,
                        "actor_id": actor_id,
                        "reason": "unknown_condition" if matched is None else "condition_unmet",
                    }
                )

        # Passes 1..max_depth: recursive activation using previous-depth frontier to enforce exact depth cap.
        for depth in range(1, max_depth + 1):
            frontier_ids = set(visited_ids)
            frontier_folded = activated_folded
            newly_added: list[tuple[dict[str, Any], str]] = []
            for entry in eligible_entries:
                eid = entry["id"]
                if eid in visited_ids:
                    continue
                if not _has_recursive_trigger(entry.get("activation")):
                    continue
                matched = evaluate_activation(
                    entry.get("activation"),
                    authorized_text=auth_text,
                    authorized_folded=auth_folded,
                    authorized_entities=auth_entities,
                    actor_id=actor_id,
                    actor_loc=actor_loc,
                    user_loc=user_loc,
                    relationships=relationships,
                    activities=activities,
                    active_speaker_id=active_speaker,
                    activated_ids=frontier_ids,
                    activated_folded=frontier_folded,
                    world_clock=world_clock,
                    goals=goals,
                    plot_threads=plot_threads,
                    active_action=active_action,
                    turn=turn,
                    branch_id=branch_id,
                    entry_id=eid,
                )
                if matched is True:
                    newly_added.append((entry, f"recursive_d{depth}"))
            if not newly_added:
                break
            for entry, reason in newly_added:
                visited_ids.add(entry["id"])
                candidates.append((entry, reason))
                activated_folded += " " + fold_vi(entry["content"])

        # Also record unmet recursive entries cleanly in rejected_trace.
        for entry in eligible_entries:
            eid = entry["id"]
            if eid not in visited_ids and _has_recursive_trigger(entry.get("activation")):
                rejected_trace.append(
                    {"id": eid, "actor_id": actor_id, "reason": "recursive_depth_or_unmet"}
                )

        # Conflict resolution within exclusion groups.
        by_group: dict[str, list[tuple[dict[str, Any], str]]] = {}
        resolved: list[tuple[dict[str, Any], str]] = []
        for entry, reason in candidates:
            group = (entry.get("conflict") or {}).get("group")
            if not group:
                resolved.append((entry, reason))
            else:
                by_group.setdefault(group, []).append((entry, reason))

        for items in by_group.values():
            if len(items) == 1:
                resolved.append(items[0])
                continue
            strategy = max(
                (
                    (item[0].get("conflict") or {}).get("strategy", "highest_priority")
                    for item in items
                ),
                key=lambda s: _CONFLICT_STRATEGY_RANK.get(s, 2),
            )
            if strategy == "merge":
                resolved.extend(items)
            elif strategy == "reject_conflict":
                for entry, _ in items:
                    rejected_trace.append(
                        {"id": entry["id"], "actor_id": actor_id, "reason": "conflict_rejected"}
                    )
            elif strategy == "prefer_authoritative_source":
                ranked = sorted(
                    items,
                    key=lambda x: (
                        -_SOURCE_AUTHORITY.get(x[0].get("source", "user_extension"), 0),
                        -int((x[0].get("placement") or {}).get("priority", 50)),
                        x[0]["id"],
                    ),
                )
                resolved.append(ranked[0])
                for entry, _ in ranked[1:]:
                    rejected_trace.append(
                        {"id": entry["id"], "actor_id": actor_id, "reason": "conflict_superseded"}
                    )
            else:  # highest_priority
                ranked = sorted(
                    items,
                    key=lambda x: (
                        -int((x[0].get("placement") or {}).get("priority", 50)),
                        x[0]["id"],
                    ),
                )
                resolved.append(ranked[0])
                for entry, _ in ranked[1:]:
                    rejected_trace.append(
                        {"id": entry["id"], "actor_id": actor_id, "reason": "conflict_priority"}
                    )

        for entry, reason in resolved:
            global_candidates.append((actor_id, entry, reason))

    global_candidates.sort(
        key=lambda row: (
            -int((row[1].get("placement") or {}).get("priority", 50)),
            row[1]["id"],
            row[0],
        )
    )
    total_selected = 0
    for actor_id, entry, reason in global_candidates:
        if total_selected >= max_active:
            rejected_trace.append(
                {"id": entry["id"], "actor_id": actor_id, "reason": "max_active_entries"}
            )
            continue
        entry_cap = min(max_entry_tok, int((entry.get("budget") or {}).get("max_tokens", 200)))
        content = _trim_content_to_budget(entry["content"], entry_cap)
        item = {
            "id": entry["id"],
            "kind": entry["kind"],
            "section": (entry.get("placement") or {}).get("section", "world_lore"),
            "priority": int((entry.get("placement") or {}).get("priority", 50)),
            "trust": entry.get("trust_level", "untrusted_data"),
            "content": content,
        }
        actor_bucket = per_actor.setdefault(actor_id, [])
        actor_bucket.append(item)
        if approx_tokens(per_actor) > stage_budget:
            actor_bucket.pop()
            if not actor_bucket:
                del per_actor[actor_id]
            rejected_trace.append(
                {"id": entry["id"], "actor_id": actor_id, "reason": "budget_exceeded"}
            )
            continue
        total_selected += 1
        if entry["id"] not in all_active_ids:
            all_active_ids.append(entry["id"])
        activated_trace.append(
            {
                "id": entry["id"],
                "actor_id": actor_id,
                "kind": entry["kind"],
                "section": item["section"],
                "priority": item["priority"],
                "source": entry.get("source", "user_extension"),
                "reason": reason,
                "tokens_est": approx_tokens(item),
            }
        )
        if not preview and entry["id"] not in updated_counters:
            prev_c = dict(base_counters.get(entry["id"]) or {})
            sticky_total = int((entry.get("lifetime") or {}).get("sticky_turns", 0))
            cooldown_total = int((entry.get("lifetime") or {}).get("cooldown_turns", 0))
            prev_sticky = int(prev_c.get("sticky_remaining", 0))
            next_sticky = max(0, prev_sticky - 1) if reason == "sticky" else sticky_total
            cooldown_until = (
                turn + cooldown_total + 1 if (cooldown_total > 0 and next_sticky == 0) else 0
            )
            counter_row = {
                "activation_count": int(prev_c.get("activation_count", 0)) + 1,
                "last_activated_turn": turn,
                "sticky_remaining": next_sticky,
                "cooldown_until_turn": cooldown_until,
            }
            next_counters[entry["id"]] = counter_row
            updated_counters[entry["id"]] = deepcopy(counter_row)

    tokens_est = approx_tokens(per_actor) if per_actor else 0
    ctx_encoded = json.dumps(per_actor, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    context_hash = hashlib.sha256(
        f"{acc.get('profile_version', 1)}:{stage}:{ctx_encoded}".encode()
    ).hexdigest()[:16]

    return {
        "enabled": True,
        "mode": acc.get("mode", "advanced"),
        "profile_version": int(acc.get("profile_version", 1)),
        "stage": stage,
        "per_actor": per_actor,
        "active_entry_ids": all_active_ids,
        "trace": {"activated": activated_trace, "rejected": rejected_trace},
        "tokens_est": tokens_est,
        "context_hash": context_hash,
        "cognition_hash": cognition_acc_hash(acc),
        "next_counters": next_counters,
        "updated_counters": updated_counters,
    }


def preview_acc_context(
    world: dict[str, Any],
    state: dict[str, Any],
    *,
    draft_text: str | None = None,
    view_scope: Literal["player", "author", "debug"] = "debug",
    branch_id: str | None = None,
) -> dict[str, Any]:
    """Local 0-LLM-call Prompt Inspector preview respecting private thought redaction & ACL."""
    clean_draft = _THOUGHT_PAREN_RE.sub("", draft_text or "").strip()
    positions = state.get("positions") or {}
    user_id = world.get("player", {}).get("id", "user")
    user_loc = positions.get(user_id)
    actors = world.get("actors") or {}

    auth_cog: dict[str, dict[str, Any]] = {}
    auth_exp: dict[str, dict[str, Any]] = {}
    for npc_id in actors:
        loc = positions.get(npc_id)
        if view_scope == "player" and loc != user_loc:
            continue
        is_present = loc == user_loc
        mem_bits = [
            str(m.get("content", ""))
            for m in (state.get("memories") or {}).values()
            if npc_id in (m.get("witnesses") or [])
            and (view_scope != "player" or user_id in (m.get("witnesses") or []))
        ][:4]
        combined_text = " ".join([clean_draft if is_present else "", *mem_bits]).strip()
        auth_cog[npc_id] = {"text": combined_text, "entities": {npc_id}, "location": loc}
        if is_present:
            auth_exp[npc_id] = {
                "text": combined_text,
                "entities": {npc_id},
                "location": loc,
                "speaker_id": npc_id,
            }

    cog = compile_acc_stage(
        world,
        state,
        stage="cognition",
        authorized_by_actor=auth_cog,
        branch_id=branch_id,
        preview=True,
    )
    exp = compile_acc_stage(
        world,
        state,
        stage="expression",
        authorized_by_actor=auth_exp,
        branch_id=branch_id,
        preview=True,
    )
    if view_scope == "player":
        for stage_res in (cog, exp):
            stage_res["trace"]["rejected"] = [
                row
                for row in stage_res["trace"]["rejected"]
                if row.get("reason") != "acl_narrator_only"
            ]
    return {
        "enabled": cog["enabled"],
        "mode": cog["mode"],
        "profile_version": cog["profile_version"],
        "view_scope": view_scope,
        "cognition": {
            "tokens_est": 0 if view_scope == "player" else cog["tokens_est"],
            "active_entry_ids": [] if view_scope == "player" else cog["active_entry_ids"],
            "context_hash": "" if view_scope == "player" else cog["context_hash"],
            "trace": {"activated": [], "rejected": []} if view_scope == "player" else cog["trace"],
            "entries_by_actor": {} if view_scope == "player" else cog["per_actor"],
        },
        "expression": {
            "tokens_est": exp["tokens_est"],
            "active_entry_ids": exp["active_entry_ids"],
            "context_hash": exp["context_hash"],
            "trace": exp["trace"],
            "entries_by_actor": exp["per_actor"],
        },
    }
