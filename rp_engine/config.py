"""Pydantic-validated YAML configuration, policy, and Native Character Pack loaders."""

from __future__ import annotations

from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _PermissiveModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class ApiBudgetConfig(_PermissiveModel):
    max_llm_calls_per_generation: int = Field(default=2, ge=1, le=2)
    allow_third_llm_call_on_error: bool = False


class EmbeddingConfig(_PermissiveModel):
    mode: str = "onnx"
    onnx_model: str = "intfloat/multilingual-e5-small"
    google_model: str = "gemini-embedding-001"


class SimulationConfig(_PermissiveModel):
    emotion_half_life_seconds: int = Field(default=1800, ge=60)
    emotion_baseline: float = Field(default=0.10, ge=0.0, le=1.0)
    mood_drift_alpha: float = Field(default=0.10, ge=0.0, le=1.0)
    mood_half_life_seconds: int = Field(default=21600, ge=60)
    needs_rates_per_hour: dict[str, float] = Field(default_factory=dict)


class DecisionConfig(_PermissiveModel):
    temperature: float = Field(default=0.05, ge=0.0, le=2.0)
    max_utility_gap: float = Field(default=0.15, ge=0.0, le=1.0)
    utility_threshold: float = Field(default=0.40, ge=0.0, le=1.0)
    speaker_cooldown_seconds: int = Field(default=30, ge=0)


class ContextBudgetConfig(_PermissiveModel):
    cognition_max_tokens: int = Field(default=8000, ge=1000)
    expression_max_tokens: int = Field(default=4000, ge=800)
    reference_max_tokens: int = Field(default=1200, ge=200)


class EngineConfig(_PermissiveModel):
    schema_version: int = 1
    api_budget: ApiBudgetConfig = Field(default_factory=ApiBudgetConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    decision: DecisionConfig = Field(default_factory=DecisionConfig)
    context_budget: ContextBudgetConfig = Field(default_factory=ContextBudgetConfig)
    cognitive_knowledge: dict[str, Any] = Field(default_factory=dict)


class PolicyDocument(_PermissiveModel):
    policy_version: int = Field(default=1, ge=1)


class CharacterProfilePack(_PermissiveModel):
    character_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    age: int = Field(default=24, ge=0)
    accepts_invites: bool = True
    aliases: list[str] = Field(default_factory=list)
    voice: str = ""
    pronouns: dict[str, list[str]] = Field(default_factory=dict)
    personality: dict[str, float] = Field(default_factory=dict)
    decision_weights: dict[str, float] = Field(default_factory=dict)
    default_dynamic_state: dict[str, float] = Field(default_factory=dict)


class BoundariesPack(_PermissiveModel):
    hard_boundaries: list[str] = Field(default_factory=list)
    action_thresholds: dict[str, dict[str, Any]] = Field(default_factory=dict)


class SkillPack(_PermissiveModel):
    skill_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    steps: list[str] = Field(default_factory=list)
    typical_duration_seconds: int = Field(default=0, ge=0)


_POLICY_NAMES = (
    "authority",
    "action_registry",
    "perception_rules",
    "decision_rules",
    "validation_rules",
)


def _data_dir() -> Path:
    return Path(__file__).with_name("data")


def _read_yaml(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise TypeError(f"Expected YAML mapping in {path}")
    return raw


@cache
def _load_engine_config_cached() -> dict[str, Any]:
    path = _data_dir() / "engine.config.yaml"
    cfg = EngineConfig.model_validate(_read_yaml(path))
    return cfg.model_dump()


def load_engine_config() -> dict[str, Any]:
    """Load validated master engine configuration from `data/engine.config.yaml`."""
    return deepcopy(_load_engine_config_cached())


@cache
def _load_policy_cached(name: str) -> dict[str, Any]:
    if name not in _POLICY_NAMES:
        raise ValueError(f"Unknown policy: {name!r}")
    path = _data_dir() / "policies" / f"{name}.yaml"
    doc = PolicyDocument.model_validate(_read_yaml(path))
    return doc.model_dump()


def load_policy(name: str) -> dict[str, Any]:
    """Load and Pydantic-validate a policy YAML file under `data/policies/`."""
    return deepcopy(_load_policy_cached(name))


def load_all_policies() -> dict[str, dict[str, Any]]:
    """Return all validated YAML policies keyed by policy name."""
    return {name: load_policy(name) for name in _POLICY_NAMES}


def policy_versions_summary() -> dict[str, int]:
    """Return compact `{policy_name: policy_version}` summary plus `engine_schema`."""
    summary = {name: int(_load_policy_cached(name)["policy_version"]) for name in _POLICY_NAMES}
    summary["engine_schema"] = int(_load_engine_config_cached()["schema_version"])
    return summary


def resolve_character_pack_dir(pack_dir: Path | str) -> Path:
    candidate = Path(pack_dir)
    if candidate.is_dir():
        return candidate
    rel = _data_dir() / "characters" / str(pack_dir)
    if rel.is_dir():
        return rel
    raise FileNotFoundError(f"Character pack directory not found: {pack_dir!r}")


def load_character_pack(pack_dir: Path | str, *, complete: bool = False) -> dict[str, Any]:
    """Load a Native Character Pack (`SOUL.md`, `VOICE.md`, `*.yaml`, `SKILLS/`) into actor config."""
    root = resolve_character_pack_dir(pack_dir)
    profile_path = root / "PROFILE.yaml"
    if complete and (
        not all((root / name).is_file() for name in ("SOUL.md", "VOICE.md", "BOUNDARIES.yaml"))
        or not (root / "SKILLS").is_dir()
    ):
        raise ValueError("incomplete_character_pack")
    if not profile_path.is_file():
        raise FileNotFoundError(f"Missing PROFILE.yaml in character pack {root}")
    profile = CharacterProfilePack.model_validate(_read_yaml(profile_path)).model_dump()

    soul = (
        (root / "SOUL.md").read_text(encoding="utf-8").strip()
        if (root / "SOUL.md").is_file()
        else ""
    )
    voice_doc = (
        (root / "VOICE.md").read_text(encoding="utf-8").strip()
        if (root / "VOICE.md").is_file()
        else ""
    )
    if complete and (not soul or not voice_doc):
        raise ValueError("incomplete_character_pack")

    boundaries_list: list[str] = []
    boundary_thresholds: dict[str, Any] = {}
    if (root / "BOUNDARIES.yaml").is_file():
        boundaries = BoundariesPack.model_validate(_read_yaml(root / "BOUNDARIES.yaml"))
        boundaries_list = boundaries.hard_boundaries
        boundary_thresholds = boundaries.action_thresholds

    appraisal_profile: dict[str, dict[str, float]] = {}
    if (root / "APPRAISAL.yaml").is_file():
        app_raw = _read_yaml(root / "APPRAISAL.yaml")
        appraisal_profile = {
            "sensitivities": {
                str(k): round(min(1.0, max(0.0, float(v))), 2)
                for k, v in (app_raw.get("sensitivities") or {}).items()
            },
            "tendencies": {
                str(k): round(min(1.0, max(0.0, float(v))), 2)
                for k, v in (app_raw.get("tendencies") or {}).items()
            },
        }

    skills: list[dict[str, Any]] = []
    skills_dir = root / "SKILLS"
    if skills_dir.is_dir():
        for skill_file in sorted(skills_dir.iterdir()):
            if skill_file.suffix in {".yaml", ".yml"} and skill_file.is_file():
                skill = SkillPack.model_validate(_read_yaml(skill_file))
                skills.append(skill.model_dump(exclude_unset=True))
    skill_ids = [skill["skill_id"] for skill in skills]
    if len(skill_ids) != len(set(skill_ids)):
        raise ValueError("duplicate_character_skill")

    voice_summary = profile.get("voice") or (voice_doc.splitlines()[0] if voice_doc else "")
    return {
        "character_id": profile["character_id"],
        "name": profile["name"],
        "age": profile["age"],
        "accepts_invites": profile["accepts_invites"],
        "aliases": profile["aliases"],
        "voice": voice_summary,
        "voice_examples": voice_doc,
        "soul": soul,
        "pronouns": profile["pronouns"] or {"user": ["tôi", "bạn"], "default": ["tôi", "bạn"]},
        "personality": profile["personality"],
        "decision_weights": profile["decision_weights"],
        "default_dynamic_state": profile["default_dynamic_state"],
        "boundaries": boundaries_list,
        "boundary_thresholds": boundary_thresholds,
        "appraisal_profile": appraisal_profile,
        "skills": skills,
    }
