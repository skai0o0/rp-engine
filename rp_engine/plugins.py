"""Phase 06 Opt-In Modular Adventure Gameplay Plugins (0 LLM calls, Engine-Authoritative)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

ALL_PLUGIN_MODULES: tuple[str, ...] = (
    "progression",
    "skills",
    "quests",
    "achievements",
    "economy",
    "crafting",
    "factions",
)

SKILL_TREE: dict[str, dict[str, Any]] = {
    "keen_observation": {
        "id": "keen_observation",
        "name": "Quan sát tinh tường",
        "description": "Nhận diện chi tiết đồ vật và đầu mối không gian nhanh hơn.",
        "cost": 1,
        "requires": [],
        "bonus": "+15% XP khi khám phá phòng mới",
    },
    "empathy_insight": {
        "id": "empathy_insight",
        "name": "Thấu cảm tinh tế",
        "description": "Giữ nhịp đối thoại bình tĩnh và nắm bắt sắc thái câu chuyện.",
        "cost": 1,
        "requires": ["keen_observation"],
        "bonus": "+10 điểm danh tiếng khi hòa giải",
    },
    "persuasion": {
        "id": "persuasion",
        "name": "Thuyết phục khéo léo",
        "description": "Mở thêm lựa chọn ngoại giao và giao thương thuận lợi.",
        "cost": 2,
        "requires": ["empathy_insight"],
        "bonus": "-10% chi phí chế tác/mua sắm",
    },
    "lockcraft": {
        "id": "lockcraft",
        "name": "Kỹ nghệ ổ khóa",
        "description": "Hiểu cấu tạo chìa khóa và cơ chế cửa trong thế giới.",
        "cost": 1,
        "requires": ["keen_observation"],
        "bonus": "+25 XP khi mở khóa thành công",
    },
    "culinary_craft": {
        "id": "culinary_craft",
        "name": "Pha chế & Bếp núc",
        "description": "Chế biến trà ấm và vật phẩm hỗ trợ sinh hoạt.",
        "cost": 1,
        "requires": [],
        "bonus": "Mở công thức Trà thảo mộc ấm",
    },
}

CRAFTING_RECIPES: dict[str, dict[str, Any]] = {
    "warm_tea": {
        "id": "warm_tea",
        "name": "Trà thảo mộc ấm",
        "description": "Món quà nhỏ xua tan không khí căng thẳng.",
        "cost_currency": 15,
        "required_items": [],
        "slot": "tool",
        "effect": "+15 XP & vật phẩm quà tặng",
    },
    "peace_note": {
        "id": "peace_note",
        "name": "Thiệp viết tay chân thành",
        "description": "Lời nhắn viết tay bày tỏ sự trân trọng.",
        "cost_currency": 10,
        "required_items": [],
        "slot": "accessory",
        "effect": "+5 thiện cảm cộng đồng khi trang bị",
    },
    "lucky_charm": {
        "id": "lucky_charm",
        "name": "Bùa bình an nhỏ",
        "description": "Món đồ kỷ niệm tinh tế mang bên mình.",
        "cost_currency": 25,
        "required_items": [],
        "slot": "accessory",
        "effect": "+10% kinh nghiệm mỗi lượt",
    },
}

ACHIEVEMENT_DEFS: dict[str, dict[str, str]] = {
    "first_dialogue": {
        "id": "first_dialogue",
        "name": "Mở lời đầu tiên",
        "description": "Bắt đầu cuộc trò chuyện đầu tiên trong phiên.",
    },
    "room_explorer": {
        "id": "room_explorer",
        "name": "Người khám phá",
        "description": "Đặt chân tới ít nhất 3 không gian khác nhau.",
    },
    "door_opener": {
        "id": "door_opener",
        "name": "Mở lối thông thương",
        "description": "Mở một cánh cửa bị đóng hoặc bị khóa.",
    },
    "skill_initiate": {
        "id": "skill_initiate",
        "name": "Khởi đầu kỹ năng",
        "description": "Mở khóa kỹ năng đầu tiên trong Skill Tree.",
    },
    "artisan_crafter": {
        "id": "artisan_crafter",
        "name": "Bàn tay khéo léo",
        "description": "Chế tác vật phẩm đầu tiên thành công.",
    },
}


def default_plugins_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "modules": {mod: False for mod in ALL_PLUGIN_MODULES},
    }


def normalize_plugins_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = default_plugins_config()
    if not isinstance(raw, dict):
        return base
    enabled = bool(raw.get("enabled", False))
    raw_mods = raw.get("modules") if isinstance(raw.get("modules"), dict) else {}
    modules = {
        mod: bool(raw_mods.get(mod, enabled if not raw_mods else False))
        for mod in ALL_PLUGIN_MODULES
    }
    if enabled and not any(modules.values()):
        modules = {mod: True for mod in ALL_PLUGIN_MODULES}
    return {"enabled": enabled, "modules": modules}


def ensure_gameplay_state(world: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    """Hydrate `plugins` & `gameplay` structures cleanly without mutating un-enabled legacy sessions."""
    plugins = normalize_plugins_config(state.get("plugins"))
    state["plugins"] = plugins
    gameplay = state.setdefault("gameplay", {})
    gameplay.setdefault("level", 1)
    gameplay.setdefault("xp", 0)
    gameplay.setdefault("next_level_xp", 100)
    gameplay.setdefault("skill_points", 1)
    gameplay.setdefault("unlocked_skills", [])
    gameplay.setdefault("currency", 50)
    gameplay.setdefault("currency_name", "Xu bạc")
    gameplay.setdefault("equipment", {"accessory": None, "tool": None, "attire": None})
    gameplay.setdefault("crafted_items", [])
    gameplay.setdefault("achievements", [])
    if "quests" not in gameplay:
        first_actor = next(iter(world.get("actors") or {}), "npc")
        first_name = ((world.get("actors") or {}).get(first_actor) or {}).get("name", first_actor)
        locs = list(world.get("locations") or {})
        user_loc = (state.get("positions") or {}).get(
            (world.get("player") or {}).get("id", "user"), ""
        )
        target_loc = next((loc for loc in locs if loc != user_loc), user_loc)
        loc_name = ((world.get("locations") or {}).get(target_loc) or {}).get("name", target_loc)
        gameplay["quests"] = [
            {
                "id": "q_talk_first",
                "title": f"Trò chuyện cùng {first_name}",
                "kind": "talk_to_npc",
                "target": first_actor,
                "status": "active",
                "reward_xp": 40,
                "reward_currency": 15,
            },
            {
                "id": "q_explore_room",
                "title": f"Bước tới {loc_name}",
                "kind": "visit_location",
                "target": target_loc,
                "status": "active",
                "reward_xp": 60,
                "reward_currency": 20,
            },
        ]
    gameplay.setdefault(
        "factions",
        {
            "shared_house": {"name": "Cộng đồng cư dân", "reputation": 10},
        },
    )
    return gameplay


def _award_xp(gameplay: dict[str, Any], delta: int) -> None:
    if delta <= 0:
        return
    bonus = 1.1 if "lucky_charm" in gameplay.get("crafted_items", []) else 1.0
    gameplay["xp"] = int(gameplay.get("xp", 0)) + round(delta * bonus)
    while gameplay["xp"] >= int(gameplay.get("next_level_xp", 100)):
        gameplay["xp"] -= int(gameplay.get("next_level_xp", 100))
        gameplay["level"] = int(gameplay.get("level", 1)) + 1
        gameplay["skill_points"] = int(gameplay.get("skill_points", 0)) + 1
        gameplay["next_level_xp"] = 100 * gameplay["level"]


def _unlock_achievement(gameplay: dict[str, Any], ach_id: str) -> None:
    if ach_id not in ACHIEVEMENT_DEFS:
        return
    owned = gameplay.setdefault("achievements", [])
    if not any(row.get("id") == ach_id for row in owned):
        owned.append({**ACHIEVEMENT_DEFS[ach_id]})


def advance_gameplay_plugins(
    world: dict[str, Any], state: dict[str, Any], commit_events: list[dict[str, Any]]
) -> dict[str, Any]:
    """Advance Adventure Gameplay Plugins deterministically on committed turns (0 LLM calls)."""
    plugins = normalize_plugins_config(state.get("plugins"))
    if not plugins["enabled"]:
        return {}
    gameplay = ensure_gameplay_state(world, state)
    mods = plugins["modules"]
    summary: dict[str, Any] = {"xp_gained": 0, "completed_quests": [], "new_achievements": []}
    before_ach = {a["id"] for a in gameplay.get("achievements", [])}

    user_id = str((world.get("player") or {}).get("id") or "user")
    user_events = [ev for ev in commit_events if ev.get("actor_id") == user_id]
    said = any(
        ev.get("kind") == "say" and ev.get("payload", {}).get("outcome") == "ok"
        for ev in user_events
    )
    moved = any(
        ev.get("kind") == "move" and ev.get("payload", {}).get("outcome") == "ok"
        for ev in user_events
    )
    opened = any(
        ev.get("kind") == "open" and ev.get("payload", {}).get("outcome") == "ok"
        for ev in user_events
    )
    took = any(
        ev.get("kind") == "take" and ev.get("payload", {}).get("outcome") == "ok"
        for ev in user_events
    )

    xp_delta = 15 if user_events else 0
    if said:
        xp_delta += 15
    if moved:
        xp_delta += 15 if "keen_observation" not in gameplay["unlocked_skills"] else 20
    if opened:
        xp_delta += 25 if "lockcraft" in gameplay["unlocked_skills"] else 10
    if took:
        xp_delta += 10

    if mods.get("quests"):
        discovered = set(state.get("discovered_locations") or [])
        held = set((state.get("inventory") or {}).get(user_id, []))
        talked_targets = {
            ev.get("payload", {}).get("target")
            for ev in user_events
            if ev.get("kind") == "say" and ev.get("payload", {}).get("outcome") == "ok"
        }
        npc_speakers = {ev.get("actor_id") for ev in commit_events if ev.get("kind") == "npc_say"}
        for q in gameplay.get("quests") or []:
            if q.get("status") != "active":
                continue
            done = (
                (q["kind"] == "visit_location" and q["target"] in discovered)
                or (q["kind"] == "obtain_item" and q["target"] in held)
                or (
                    q["kind"] == "talk_to_npc"
                    and (q["target"] in talked_targets or q["target"] in npc_speakers)
                )
            )
            if done:
                q["status"] = "completed"
                summary["completed_quests"].append(q["id"])
                xp_delta += int(q.get("reward_xp", 30))
                if mods.get("economy"):
                    gameplay["currency"] = int(gameplay.get("currency", 0)) + int(
                        q.get("reward_currency", 10)
                    )

    if mods.get("progression"):
        _award_xp(gameplay, xp_delta)
        summary["xp_gained"] = xp_delta

    if mods.get("factions") and said:
        rep_gain = 10 if "empathy_insight" in gameplay["unlocked_skills"] else 5
        fac = gameplay["factions"].setdefault(
            "shared_house", {"name": "Cộng đồng cư dân", "reputation": 10}
        )
        fac["reputation"] = min(100, int(fac.get("reputation", 0)) + rep_gain)

    if mods.get("achievements"):
        if said:
            _unlock_achievement(gameplay, "first_dialogue")
        if len(state.get("discovered_locations") or []) >= 3:
            _unlock_achievement(gameplay, "room_explorer")
        if opened:
            _unlock_achievement(gameplay, "door_opener")
        if gameplay.get("unlocked_skills"):
            _unlock_achievement(gameplay, "skill_initiate")
        if gameplay.get("crafted_items"):
            _unlock_achievement(gameplay, "artisan_crafter")

    after_ach = {a["id"] for a in gameplay.get("achievements", [])}
    summary["new_achievements"] = sorted(after_ach - before_ach)
    return summary


def execute_plugin_action(
    world: dict[str, Any], state: dict[str, Any], action: str, target_id: str
) -> dict[str, Any]:
    """Execute engine-authoritative plugin mutation (`unlock_skill`, `craft_item`, `equip_item`)."""
    next_state = deepcopy(state)
    plugins = normalize_plugins_config(next_state.get("plugins"))
    if not plugins["enabled"]:
        raise ValueError("plugin_disabled")
    gameplay = ensure_gameplay_state(world, next_state)
    mods = plugins["modules"]

    if action == "unlock_skill":
        if not mods.get("skills"):
            raise ValueError("plugin_disabled")
        skill = SKILL_TREE.get(target_id)
        if not skill:
            raise ValueError("unknown_skill")
        unlocked = gameplay["unlocked_skills"]
        if target_id in unlocked:
            raise ValueError("already_unlocked")
        if not set(skill.get("requires") or []) <= set(unlocked):
            raise ValueError("prerequisite_missing")
        cost = int(skill["cost"])
        if int(gameplay.get("skill_points", 0)) < cost:
            raise ValueError("insufficient_points")
        gameplay["skill_points"] -= cost
        unlocked.append(target_id)
        if mods.get("achievements"):
            _unlock_achievement(gameplay, "skill_initiate")
        return next_state

    if action == "craft_item":
        if not mods.get("crafting"):
            raise ValueError("plugin_disabled")
        recipe = CRAFTING_RECIPES.get(target_id)
        if not recipe:
            raise ValueError("unknown_recipe")
        cost = int(recipe.get("cost_currency", 10))
        if "persuasion" in gameplay["unlocked_skills"]:
            cost = max(1, int(cost * 0.9))
        if int(gameplay.get("currency", 0)) < cost:
            raise ValueError("insufficient_currency")
        user_id = str((world.get("player") or {}).get("id") or "user")
        held = set((next_state.get("inventory") or {}).get(user_id, []))
        if not set(recipe.get("required_items") or []) <= held:
            raise ValueError("missing_item")
        gameplay["currency"] -= cost
        gameplay["crafted_items"].append(target_id)
        if mods.get("progression"):
            _award_xp(gameplay, 15)
        if mods.get("achievements"):
            _unlock_achievement(gameplay, "artisan_crafter")
        return next_state

    if action == "equip_item":
        if not mods.get("economy") and not mods.get("crafting"):
            raise ValueError("plugin_disabled")
        user_id = str((world.get("player") or {}).get("id") or "user")
        held = set((next_state.get("inventory") or {}).get(user_id, []))
        crafted = set(gameplay.get("crafted_items") or [])
        if target_id not in held and target_id not in crafted:
            raise ValueError("missing_item")
        slot = (CRAFTING_RECIPES.get(target_id) or {}).get("slot", "tool")
        gameplay["equipment"][slot] = target_id
        return next_state

    raise ValueError("invalid_plugin_action")


def gameplay_read_model(world: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    plugins = normalize_plugins_config(state.get("plugins"))
    gameplay = deepcopy(ensure_gameplay_state(world, deepcopy(state)))
    discovered = len(state.get("discovered_locations") or [])
    total_locs = max(1, len(world.get("locations") or {}))
    return {
        "enabled": plugins["enabled"],
        "modules": plugins["modules"],
        "exploration": {
            "discovered": discovered,
            "total": total_locs,
            "percent": round((discovered / total_locs) * 100),
        },
        "state": gameplay,
        "catalogs": {
            "skills": list(SKILL_TREE.values()),
            "recipes": list(CRAFTING_RECIPES.values()),
            "achievements": list(ACHIEVEMENT_DEFS.values()),
        },
    }
