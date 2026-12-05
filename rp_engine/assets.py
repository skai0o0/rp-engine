"""Phase 05 & 07 Visual Asset Registry, Safe Upload Store & Public Cinematic Resolvers (0 LLM calls)."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from .memory import fold_vi, normalize_memory

ASSET_TYPES = frozenset(
    {
        "world_cover",
        "character_portrait",
        "location_background",
        "item_icon",
        "achievement_icon",
        "chapter_cover",
        "memory_cg",
    }
)
_ASSET_ID_RE = re.compile(r"^[a-zA-Z0-9_.-]{2,64}$")
_MIME_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/svg+xml": "svg",
}
_EXT_TO_MIME = {ext: mime for mime, ext in _MIME_TO_EXT.items()}
_MAX_UPLOAD_BYTES = 350 * 1024
_SVG_UNSAFE_RE = re.compile(
    r"(?:<\s*script\b|<\s*foreignObject\b|javascript\s*:|\bon[a-z]+\s*=)",
    re.IGNORECASE,
)


def assets_dir() -> Path:
    configured = os.environ.get("RP_ASSETS_DIR", "").strip()
    return Path(configured) if configured else Path(".runtime/assets")


def _registry_path() -> Path:
    return assets_dir() / "registry.json"


def _files_dir() -> Path:
    return assets_dir() / "files"


def _sanitize_url(url: str | None) -> str | None:
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or len(cleaned) > 512 or any(ch in cleaned for ch in ("\r", "\n", "\t", "\\")):
        return None
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() == "https" and parsed.netloc:
        return cleaned
    return None


def _read_registry() -> dict[str, dict[str, Any]]:
    p = _registry_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _write_registry(data: dict[str, dict[str, Any]]) -> None:
    root = assets_dir()
    root.mkdir(parents=True, exist_ok=True)
    _registry_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _validate_image_bytes(raw: bytes, mime_type: str) -> None:
    if not raw or len(raw) > _MAX_UPLOAD_BYTES:
        raise ValueError("unsafe_asset")
    if mime_type == "image/png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("unsafe_asset")
    if mime_type == "image/jpeg" and not raw.startswith(b"\xff\xd8\xff"):
        raise ValueError("unsafe_asset")
    if mime_type == "image/webp" and (len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP"):
        raise ValueError("unsafe_asset")
    if mime_type == "image/svg+xml":
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("unsafe_asset") from None
        if "<svg" not in text.lower() or _SVG_UNSAFE_RE.search(text):
            raise ValueError("unsafe_asset")


def register_asset(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and persist a visual asset record (URL or sanitized upload) in Asset Registry."""
    asset_id = str(payload.get("id") or "").strip()
    if not _ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("invalid_asset_id")
    asset_type = str(payload.get("type") or "").strip()
    if asset_type not in ASSET_TYPES:
        raise ValueError("invalid_asset_type")
    entity_id = str(payload.get("entity_id") or "").strip()
    if not entity_id or len(entity_id) > 64:
        raise ValueError("invalid_entity_id")

    reg = _read_registry()
    version = int(reg[asset_id].get("version", 0)) + 1 if asset_id in reg else 1

    ext: str | None = None
    mime_type: str | None = None
    uri = _sanitize_url(payload.get("url"))
    b64 = payload.get("data_base64")
    if b64 is not None:
        mime = str(payload.get("mime_type") or "").strip().lower()
        if mime not in _MIME_TO_EXT:
            raise ValueError("unsafe_asset")
        raw_b64 = str(b64).strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("unsafe_asset") from None
        _validate_image_bytes(raw, mime)
        ext = _MIME_TO_EXT[mime]
        mime_type = mime
        fdir = _files_dir()
        fdir.mkdir(parents=True, exist_ok=True)
        for old_ext in _EXT_TO_MIME:
            old_file = fdir / f"{asset_id}.{old_ext}"
            if old_ext != ext and old_file.exists():
                old_file.unlink()
        (fdir / f"{asset_id}.{ext}").write_bytes(raw)
        uri = f"/api/v1/assets/files/{asset_id}"

    if not uri:
        raise ValueError("invalid_asset_source")

    record = {
        "id": asset_id,
        "type": asset_type,
        "world_id": str(payload.get("world_id") or "").strip() or None,
        "entity_id": entity_id,
        "expression": str(payload.get("expression") or "neutral").strip() or "neutral",
        "outfit": str(payload.get("outfit") or "default").strip() or "default",
        "time_of_day": str(payload.get("time_of_day") or "").strip() or None,
        "visibility_policy": str(payload.get("visibility_policy") or "character_public_appearance"),
        "version": version,
        "source": "user_upload" if b64 is not None else "external_url",
        "mime_type": mime_type,
        "ext": ext,
        "uri": uri,
        "fallback": str(payload.get("fallback") or entity_id),
    }
    reg[asset_id] = record
    _write_registry(reg)
    return deepcopy(record)


def list_assets(
    *, world_id: str | None = None, entity_id: str | None = None
) -> list[dict[str, Any]]:
    reg = _read_registry()
    items = []
    for record in reg.values():
        if world_id and record.get("world_id") not in (None, world_id):
            continue
        if entity_id and record.get("entity_id") != entity_id:
            continue
        items.append(deepcopy(record))
    return sorted(items, key=lambda item: (item["type"], item["entity_id"], item["id"]))


def get_asset_file(asset_id: str) -> tuple[bytes, str]:
    if not _ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("invalid_asset_id")
    reg = _read_registry()
    rec = reg.get(asset_id)
    if not rec or not rec.get("ext"):
        raise FileNotFoundError(asset_id)
    ext = str(rec["ext"])
    if ext not in _EXT_TO_MIME:
        raise FileNotFoundError(asset_id)
    fdir = _files_dir().resolve()
    target = (fdir / f"{asset_id}.{ext}").resolve()
    if target.parent != fdir or not target.is_file():
        raise FileNotFoundError(asset_id)
    return target.read_bytes(), str(rec.get("mime_type") or _EXT_TO_MIME[ext])


def delete_asset(asset_id: str) -> None:
    if not _ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("invalid_asset_id")
    reg = _read_registry()
    if asset_id not in reg:
        raise FileNotFoundError(asset_id)
    reg.pop(asset_id, None)
    _write_registry(reg)
    fdir = _files_dir()
    if fdir.is_dir():
        for ext in _EXT_TO_MIME:
            p = fdir / f"{asset_id}.{ext}"
            if p.is_file():
                p.unlink()


def resolve_public_expression(
    npc_id: str, messages: list[dict[str, Any]], actor_status: str
) -> str:
    """Resolve observable expression ONLY from public dialogue & visible status (never hidden emotions)."""
    if actor_status == "sleeping":
        return "sleeping"
    latest = next(
        (m for m in reversed(messages) if m.get("speaker_id") == npc_id and m.get("kind") == "npc"),
        None,
    )
    if not latest:
        return "curious" if actor_status == "busy" else "neutral"
    folded = fold_vi(str(latest.get("text") or ""))
    if any(kw in folded for kw in ("dung", "tranh ra", "khong thoai mai", "gian", "chua the")):
        return "tense"
    if any(kw in folded for kw in ("lo", "sao roi", "on khong", "benh vien", "me cau")):
        return "concerned"
    if any(kw in folded for kw in ("?", "sao vay", "tai sao", "co chuyen gi")):
        return "curious"
    if any(kw in folded for kw in ("yen tam", "u ", "vui", "cam on", "chao", "nhe")):
        return "warm"
    return "neutral"


def resolve_time_of_day(clock_seconds: int) -> tuple[str, str]:
    hour = (int(clock_seconds) % 86400) // 3600
    if 5 <= hour <= 11:
        return "morning", "Nắng sớm dịu nhẹ"
    if 12 <= hour <= 17:
        return "afternoon", "Ánh chiều ấm"
    if 18 <= hour <= 21:
        return "evening", "Hoàng hôn / Đèn vàng ấm"
    return "night", "Ánh đêm tĩnh lặng"


def _voice_profile_for_actor(npc_id: str, cfg: dict[str, Any]) -> dict[str, Any]:
    age = int(cfg.get("age", 25))
    talk = float((cfg.get("personality") or {}).get("talkativeness", 0.5))
    pitch = round(1.12 if age <= 24 else (0.96 if age >= 29 else 1.04), 2)
    rate = round(1.06 if talk >= 0.75 else (0.95 if talk <= 0.4 else 1.0), 2)
    return {
        "actor_id": npc_id,
        "lang": "vi-VN",
        "pitch": pitch,
        "rate": rate,
        "tone": "gentle" if talk >= 0.7 else "measured",
    }


def _match_registry_asset(
    reg_items: list[dict[str, Any]],
    *,
    asset_type: str,
    entity_id: str,
    world_id: str,
    expression: str | None = None,
    time_of_day: str | None = None,
) -> dict[str, Any] | None:
    matches = [
        item
        for item in reg_items
        if item["type"] == asset_type
        and item["entity_id"] == entity_id
        and item.get("world_id") in (None, world_id)
    ]
    if not matches:
        return None
    if expression:
        for item in matches:
            if item.get("expression") == expression:
                return item
    if time_of_day:
        for item in matches:
            if item.get("time_of_day") == time_of_day:
                return item
    return matches[0]


def resolve_cinematic_stage(
    world: dict[str, Any],
    state: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    scope: Literal["player", "author", "debug"] = "player",
) -> dict[str, Any]:
    """Resolve Phase 05/07 Visual Novel Stage strictly honoring 3-tier visibility & presence."""
    world_id = str(state.get("world_id") or world.get("id") or "house")
    user_id = str((world.get("player") or {}).get("id") or "user")
    user_loc = str(state["positions"][user_id])
    clock_seconds = int(state.get("clock_seconds", 68400))
    period, lighting_label = resolve_time_of_day(clock_seconds)
    reg_items = list_assets(world_id=world_id)
    world_assets = world.get("assets") or {}

    bg_rec = _match_registry_asset(
        reg_items,
        asset_type="location_background",
        entity_id=user_loc,
        world_id=world_id,
        time_of_day=period,
    )
    world_bgs = world_assets.get("backgrounds") or {}
    bg_url = (bg_rec["uri"] if bg_rec else None) or _sanitize_url(world_bgs.get(user_loc))

    last_npc_speaker = next(
        (m.get("speaker_id") for m in reversed(messages) if m.get("kind") == "npc"),
        None,
    )

    stage_cast = []
    actor_status = state.get("actor_status") or {}
    for npc_id, cfg in (world.get("actors") or {}).items():
        if state["positions"].get(npc_id) != user_loc:
            # Strict Rule: NPCs outside the current room MUST NOT appear on the cinematic stage.
            continue
        vis_status = str(actor_status.get(npc_id, "awake"))
        expr = resolve_public_expression(npc_id, messages, vis_status)
        portrait_rec = _match_registry_asset(
            reg_items,
            asset_type="character_portrait",
            entity_id=npc_id,
            world_id=world_id,
            expression=expr,
        )
        portrait_url = (
            (portrait_rec["uri"] if portrait_rec else None)
            or _sanitize_url((world_assets.get("portraits") or {}).get(npc_id))
            or _sanitize_url(cfg.get("avatar_url"))
        )
        stage_cast.append(
            {
                "id": npc_id,
                "name": cfg["name"],
                "expression": expr,
                "outfit": "default",
                "portrait_url": portrait_url,
                "focus": npc_id == last_npc_speaker,
                "voice_profile": _voice_profile_for_actor(npc_id, cfg),
            }
        )

    memories_cg = []
    for mem_id, raw in (state.get("memories") or {}).items():
        if scope == "player" and user_id not in (raw.get("witnesses") or []):
            continue
        norm = normalize_memory(mem_id, raw, world)
        cg_rec = _match_registry_asset(
            reg_items, asset_type="memory_cg", entity_id=mem_id, world_id=world_id
        )
        if cg_rec or int(norm.get("turn", 0)) >= 0:
            memories_cg.append(
                {
                    "id": mem_id,
                    "title": norm["content"][:72],
                    "turn": norm["turn"],
                    "cg_url": cg_rec["uri"] if cg_rec else None,
                    "location": norm.get("location") or user_loc,
                }
            )
    memories_cg.sort(key=lambda item: (-int(item["turn"]), item["id"]))

    cover_rec = _match_registry_asset(
        reg_items, asset_type="world_cover", entity_id=world_id, world_id=world_id
    )
    return {
        "location_id": user_loc,
        "location_name": (world.get("locations") or {}).get(user_loc, {}).get("name", user_loc),
        "time_of_day": period,
        "lighting": lighting_label,
        "background_url": bg_url,
        "world_cover_url": cover_rec["uri"] if cover_rec else None,
        "active_speaker_id": last_npc_speaker,
        "stage_cast": stage_cast,
        "memory_cgs": memories_cg[:8],
    }
