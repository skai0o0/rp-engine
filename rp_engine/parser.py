"""Local ADR-006 free-text delimiter parser.

Private thoughts inside `(...)` are stripped before segments leave this module so
they never affect fingerprints, storage, or provider contexts.
"""

from __future__ import annotations

import re
from unicodedata import category, normalize

from .entities import allows_discovery

_TOKEN_RE = re.compile(
    r"\[(?P<tag>thought|emotion|intention|narration|ooc|performed|attempted|intended|"
    r"imagined|hypothetical|remembered|negated|quoted|claimed|uncertain):(?P<tag_text>[^\]]*)\]"
    r"|\*(?P<action>[^*]+)\*|\"(?P<speech>[^\"]+)\"|“(?P<curly_speech>[^”]+)”",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(
    r"(?:\.\s+|[,;]+|\s+(?:rồi mới|rồi|sau đó|xong rồi|xong)\s+)",
    re.IGNORECASE,
)
_AND_SPLIT_RE = re.compile(r"\s+và\s+", re.IGNORECASE)
_VOCATIVE_RE = re.compile(
    r"^\s*(?:(?:chào|này|nè|ê)\s+(?:(?:chị|anh|em|cô|bạn|cậu)\s+)?(?P<greet>[^\s,.:!?]+)(?:[,:!?]|\s|$)"
    r"|(?:(?:chị|anh|em|cô|bạn|cậu)\s+)?(?P<name>[^\s,.:!?]+)\s*(?:(?:ơi|à)\b|[,:]))",
    re.IGNORECASE,
)

_SUBJ = r"(?:(?:tôi|mình|em|anh|chị|tớ|bạn)\s+)?"
_MODAL_PHRASES = (
    ("intended", r"(?:định|dự định|muốn|sắp|sẽ)\b"),
    ("attempted", r"(?:thử|cố gắng|tìm cách)\b"),
    ("imagined", r"(?:tưởng tượng|hình dung)\b"),
    ("hypothetical", r"(?:nếu|giả sử)\b"),
    ("remembered", r"(?:nhớ lại|hồi tưởng)\b"),
    ("negated", r"(?:không|chưa|chẳng)\b"),
)
_MODAL_PREFIXES = tuple(
    (modality, re.compile(rf"^{_SUBJ}{phrase}", re.IGNORECASE))
    for modality, phrase in _MODAL_PHRASES
)
_ADV_ITEM = (
    r"(?:khẽ|nhẹ nhàng|nhẹ|từ từ|chầm chậm|chậm rãi|nhanh chóng|nhanh|"
    r"vội vàng|vội|rón rén|lặng lẽ|cẩn thận|lại|tiếp tục|"
    r"quay người|đứng dậy|bước tới|đi tới|tiến tới)"
)
_PRE_MOD = rf"{_SUBJ}(?:{_ADV_ITEM}\s+)*"
_POST_ADV = r"(?:\s+(?:nhẹ nhàng|nhẹ|chậm rãi|từ từ|nhanh|vội|thẳng|lại))*"
_MOVE_PREP = r"(?:\s+(?:về phía|ra khỏi|vào|sang|qua|tới|đến|ra|trong|ngoài|khỏi|phía|về))?"

_UNLOCK_PREFIX_RE = re.compile(rf"^{_PRE_MOD}mở khóa\b\s*(?P<rest>.+)$")
_CLOSE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:đóng|khép)\b\s*(?P<rest>.+)$")
_OPEN_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:mở|đẩy|kéo|hé)\b\s*(?P<rest>.+)$")
_TAKE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:nhặt lấy|nhặt|lấy lên|lấy|cầm)\b\s*(?P<rest>.+)$")
_DROP_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:đặt|bỏ|thả|cất|để lại)\b\s*(?P<rest>.+)$")
_USE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:dùng|sử dụng)\b\s*(?P<rest>.+)$")
_INTERACT_PREFIX_RE = re.compile(
    rf"^{_PRE_MOD}(?:nắm lấy tay|nắm tay|nắm lấy|nắm|kéo tay|kéo|ôm chặt|ôm|đẩy|giữ tay|giữ|chạm vào|chạm|vỗ vai)\b\s*(?P<rest>.+)$"
)
_MOVE_RE = re.compile(
    rf"^{_PRE_MOD}(?P<verb>đi|bước|tiến|chạy|lách|chui|vào|sang|qua|tới|đến|ra|lên|xuống|về|quay lại|trở lại|rời)\b"
    rf"{_POST_ADV}{_MOVE_PREP}(?:\s+(?P<rest>.+))?$"
)
_INVITE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:mời|gọi|rủ|vẫy)\b\s*(?P<rest>.+)$")
_LOOK_RE = re.compile(rf"^{_PRE_MOD}(?:nhìn|quan sát)(?:\s+(?:quanh|xung quanh))?$")
_WAIT_RE = re.compile(rf"^{_PRE_MOD}(?:đợi|chờ)(?:\s+(?:một lúc|một chút|chút))?$")
_VOLUME_RE = re.compile(
    rf"^{_PRE_MOD}(?P<mode>thì thầm|nói nhỏ|khẽ nói|nói thầm|hét lớn|hét to|hét lên|hét|gọi to|nói lớn|nói to)"
    r"(?:\s+(?:vào tai|với)\s+(?P<actor>.+))?$"
)

_PEEK_RE = re.compile(r"\b(?:nhin|ngo|nghe|tho dau)\s+(?:vao|ra|qua)\b")
_COMPOUND_MOTION_RE = re.compile(
    r"\b(?:di|buoc|tien|chay|lach|chui)\s+(?:vao|ra|sang|qua|toi|den)\b"
)
_CLOSE_HINT_RE = re.compile(r"\b(?:dong|khep)\b")
_EXIT_HINT_RE = re.compile(r"\b(?:roi|khoi)\b")
_DIRECTIONAL_REST = frozenset(
    {"", "vao", "vao trong", "trong", "ra", "ra ngoai", "ngoai", "qua", "sang", "lai"}
)


def _fold(text: str) -> str:
    decomposed = normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    stripped = "".join(ch for ch in decomposed if category(ch) != "Mn")
    return " ".join(stripped.casefold().split())


def _door_other_side(world: dict, door_id: str, current_loc: str) -> str | None:
    for edge in world.get("edges", []):
        if edge.get("door_id") == door_id and current_loc in edge["ends"]:
            return next((end for end in edge["ends"] if end != current_loc), None)
    return None


def _single_exit_dest(world: dict, current_loc: str) -> str | None:
    dests = [
        next(end for end in edge["ends"] if end != current_loc)
        for edge in world.get("edges", [])
        if current_loc in edge["ends"]
    ]
    return dests[0] if len(dests) == 1 else None


def _match_door(rest: str, world: dict, current_loc: str) -> str | None:
    folded = _fold(rest)
    for door_id, info in world.get("doors", {}).items():
        name_fold = _fold(info["name"])
        short = name_fold.removeprefix("cua ").strip()
        if name_fold in folded or _fold(door_id) in folded or (short and f"cua {short}" in folded):
            return door_id
    if "cua" in folded:
        if loc_id := _match_location(rest, world):
            for edge in world.get("edges", []):
                if edge.get("door_id") and current_loc in edge["ends"] and loc_id in edge["ends"]:
                    return edge["door_id"]
        exits = [
            edge["door_id"]
            for edge in world.get("edges", [])
            if edge.get("door_id") and current_loc in edge["ends"]
        ]
        if len(exits) == 1:
            return exits[0]
    return None


def _match_location(rest: str, world: dict) -> str | None:
    folded = _fold(rest)
    for loc_id, info in world.get("locations", {}).items():
        name_fold = _fold(info["name"])
        short = name_fold.removeprefix("nha ").removeprefix("phong ").strip()
        if (
            name_fold in folded
            or _fold(loc_id) in folded
            or (short and short == folded)
            or (short and f" {short}" in f" {folded}")
        ):
            return loc_id
    return None


def _match_actor(rest: str, world: dict) -> str | None:
    folded = _fold(rest)
    for actor_id, info in world.get("actors", {}).items():
        names = (actor_id, info["name"], *(info.get("aliases") or []))
        if any(
            re.search(rf"\b{re.escape(_fold(name))}\b", folded)
            for name in names
            if isinstance(name, str) and name.strip()
        ):
            return actor_id
    return None


def _match_item(rest: str, world: dict) -> str | None:
    folded = _fold(rest)
    items = world.get("items") or {}
    for item_id, info in items.items():
        name_fold = _fold(info.get("name", item_id))
        if name_fold in folded or _fold(item_id) in folded:
            return item_id
    if "chia khoa" in folded:
        key_ids = [item_id for item_id, info in items.items() if info.get("unlocks")]
        if len(key_ids) == 1:
            return key_ids[0]
    return None


def _key_for_door(door_id: str, world: dict, user_inventory: list[str]) -> str | None:
    items = world.get("items") or {}
    for iid in user_inventory:
        if items.get(iid, {}).get("unlocks") == door_id:
            return iid
    for iid, info in items.items():
        if info.get("unlocks") == door_id:
            return iid
    return None


def _compound_move_dest(rest: str, door_id: str, world: dict, current_loc: str) -> str | None:
    rest_fold = _fold(rest)
    if _PEEK_RE.search(rest_fold):
        return None
    dir_match = re.search(r"\b(?:sang|qua|ra|toi|den)\s+(?P<after>.+)$", rest_fold)
    explicit_dir_loc = None
    if (
        dir_match
        and (loc := _match_location(dir_match.group("after"), world))
        and loc != current_loc
    ):
        explicit_dir_loc = loc
    should_move = bool(
        _COMPOUND_MOTION_RE.search(rest_fold)
        or re.search(r"\bvao\b", rest_fold)
        or re.search(r"\bra\s+ngoai\b", rest_fold)
        or explicit_dir_loc is not None
    )
    if not should_move:
        return None

    after_any = re.search(r"\b(?:vao|ra|sang|qua|toi|den)\s+(?P<after>.+)$", rest_fold)
    if (
        after_any
        and (explicit := _match_location(after_any.group("after"), world))
        and explicit != current_loc
    ):
        return explicit
    if other := _door_other_side(world, door_id, current_loc):
        return other
    if (fallback := _match_location(rest, world)) and fallback != current_loc:
        return fallback
    return None


def _match_volume_modifier(clause: str, world: dict) -> tuple[str, str | None, str] | None:
    cleaned = " ".join(normalize("NFC", clause).strip(" .!").split())
    lowered = cleaned.casefold()
    match = _VOLUME_RE.fullmatch(lowered)
    if not match:
        return None
    mode_fold = _fold(match.group("mode"))
    volume = "whisper" if mode_fold in {"thi tham", "noi nho", "khe noi", "noi tham"} else "shout"
    target = _match_actor(match.group("actor") or "", world)
    return volume, target, cleaned


def _match_physical_clause(
    clause: str,
    world: dict,
    virtual_loc: str,
    last_door_id: str | None,
    user_inventory: list[str],
) -> tuple[list[dict] | None, str, str | None]:
    cleaned = " ".join(normalize("NFC", clause).strip(" .!").split())
    lowered = cleaned.casefold()
    if not lowered:
        return None, virtual_loc, last_door_id
    if _LOOK_RE.fullmatch(lowered):
        return [{"kind": "look"}], virtual_loc, last_door_id
    if _WAIT_RE.fullmatch(lowered):
        return [{"kind": "wait"}], virtual_loc, last_door_id

    if (
        (match := _UNLOCK_PREFIX_RE.match(lowered))
        and (door_id := _match_door(match.group("rest"), world, virtual_loc))
        and (key_id := _key_for_door(door_id, world, user_inventory))
    ):
        return [{"kind": "use", "target": key_id}], virtual_loc, last_door_id

    if (match := _TAKE_PREFIX_RE.match(lowered)) and (
        item_id := _match_item(match.group("rest"), world)
    ):
        return [{"kind": "take", "target": item_id}], virtual_loc, last_door_id

    if (match := _DROP_PREFIX_RE.match(lowered)) and (
        item_id := _match_item(match.group("rest"), world)
    ):
        return [{"kind": "drop", "target": item_id}], virtual_loc, last_door_id

    if (match := _USE_PREFIX_RE.match(lowered)) and (
        item_id := _match_item(match.group("rest"), world)
    ):
        emitted = [{"kind": "use", "target": item_id}]
        if "mo" in _fold(match.group("rest")) and (
            door_id := _match_door(match.group("rest"), world, virtual_loc)
        ):
            emitted.append({"kind": "open", "target": door_id})
            return emitted, virtual_loc, door_id
        return emitted, virtual_loc, last_door_id

    if (match := _CLOSE_PREFIX_RE.match(lowered)) and (
        door_id := _match_door(match.group("rest"), world, virtual_loc)
    ):
        return [{"kind": "close", "target": door_id}], virtual_loc, None

    if match := _OPEN_PREFIX_RE.match(lowered):
        rest = match.group("rest")
        if door_id := _match_door(rest, world, virtual_loc):
            if _CLOSE_HINT_RE.search(_fold(rest)):
                return [{"kind": "close", "target": door_id}], virtual_loc, None
            emitted = [{"kind": "open", "target": door_id}]
            next_loc = virtual_loc
            next_door: str | None = door_id
            if dest := _compound_move_dest(rest, door_id, world, virtual_loc):
                emitted.append({"kind": "move", "target": dest})
                next_loc = dest
                next_door = None
            return emitted, next_loc, next_door

    if (
        (match := _INTERACT_PREFIX_RE.match(lowered))
        and not _match_door(match.group("rest"), world, virtual_loc)
        and (actor_id := _match_actor(match.group("rest"), world))
    ):
        return (
            [{"kind": "interact", "target": actor_id, "text": cleaned}],
            virtual_loc,
            last_door_id,
        )

    if (match := _INVITE_PREFIX_RE.match(lowered)) and (
        actor_id := _match_actor(match.group("rest"), world)
    ):
        return [{"kind": "invite", "target": actor_id}], virtual_loc, last_door_id

    if match := _MOVE_RE.match(lowered):
        rest = (match.group("rest") or "").strip()
        rest_fold = _fold(rest)
        clause_fold = _fold(lowered)
        dest: str | None = None
        if _EXIT_HINT_RE.search(clause_fold) and (
            not rest or _match_location(rest, world) == virtual_loc
        ):
            dest = _single_exit_dest(world, virtual_loc)
        elif rest and (loc_id := _match_location(rest, world)):
            dest = loc_id
        elif rest and (door_id := _match_door(rest, world, virtual_loc)):
            dest = _door_other_side(world, door_id, virtual_loc)
        elif rest_fold in _DIRECTIONAL_REST:
            if last_door_id and (door_dest := _door_other_side(world, last_door_id, virtual_loc)):
                dest = door_dest
            elif re.search(r"\b(?:ra|roi)\b", clause_fold) and (
                exit_dest := _single_exit_dest(world, virtual_loc)
            ):
                dest = exit_dest
        if dest is not None:
            return [{"kind": "move", "target": dest}], dest, None
        if (
            rest_fold not in _DIRECTIONAL_REST
            and 1 <= len(rest) <= 80
            and allows_discovery(world, virtual_loc, "location")
        ):
            name = cleaned[match.start("rest") :]
            return [{"kind": "discover_entity", "entity_type": "location", "text": name}], virtual_loc, None

    return None, virtual_loc, last_door_id


def _parse_action_block(
    block: str,
    world: dict,
    virtual_loc: str,
    last_door_id: str | None,
    default_target: str | None,
    user_inventory: list[str],
) -> tuple[list[dict], str, str | None, tuple[str, str | None, str] | None]:
    raw_parts = [part.strip(" .!") for part in _SENTENCE_SPLIT_RE.split(block) if part.strip(" .!")]
    if not raw_parts:
        return [], virtual_loc, last_door_id, None

    # Expand `và` only when the whole clause isn't an intact physical-contact interaction on an NPC.
    clauses: list[str] = []
    for part in raw_parts:
        subparts = [p.strip(" .!") for p in _AND_SPLIT_RE.split(part) if p.strip(" .!")]
        if len(subparts) > 1:
            part_norm = " ".join(normalize("NFC", part).split()).casefold()
            m_int = _INTERACT_PREFIX_RE.match(part_norm)
            has_other_physical = any(
                _match_door(sp, world, virtual_loc) is not None
                or _match_location(sp, world) is not None
                for sp in subparts[1:]
            )
            if (
                m_int
                and not _match_door(m_int.group("rest"), world, virtual_loc)
                and _match_actor(m_int.group("rest"), world)
                and not has_other_physical
            ):
                clauses.append(part)
                continue
        clauses.extend(subparts)

    if len(clauses) == 1 and (vol := _match_volume_modifier(clauses[0], world)):
        return [], virtual_loc, last_door_id, vol

    cur_loc, cur_door = virtual_loc, last_door_id
    matched: list[list[dict] | None] = []
    for clause in clauses:
        physical, cur_loc, cur_door = _match_physical_clause(
            clause, world, cur_loc, cur_door, user_inventory
        )
        matched.append(physical)
    if not any(matched):
        segment: dict = {"kind": "emote", "text": " ".join(block.split())}
        if default_target:
            segment["target"] = default_target
        return [segment], virtual_loc, last_door_id, None
    segments: list[dict] = []
    for clause, physical in zip(clauses, matched, strict=True):
        if physical is not None:
            segments.extend(physical)
        else:
            segment = {"kind": "emote", "text": " ".join(clause.split())}
            if default_target:
                segment["target"] = default_target
            segments.append(segment)
    return segments, cur_loc, cur_door, None


def _speech_target(text: str, world: dict, default_target: str | None) -> str | None:
    if default_target:
        return default_target
    if match := _VOCATIVE_RE.match(text):
        name = match.group("greet") or match.group("name")
        return _match_actor(name, world)
    return None


def _remove_thoughts(raw_text: str, private_thoughts: list[str]) -> str:
    # Strip nested and unfinished parenthetical thoughts even inside action or speech.
    public = []
    depth = 0
    start = 0
    for index, char in enumerate(raw_text):
        if char == "(":
            if depth == 0:
                start = index + 1
                public.append(" ")
            depth += 1
        elif char == ")" and depth:
            depth -= 1
            if depth == 0:
                private_thoughts.append(raw_text[start:index])
        elif depth == 0:
            public.append(char)
    if depth:
        private_thoughts.append(raw_text[start:])
    return "".join(public)


def parse_free_text(
    raw_text: str,
    world: dict,
    state: dict,
    *,
    default_target: str | None = None,
    private_thoughts: list[str] | None = None,
) -> list[dict]:
    """Parse free-form Vietnamese RP input into ordered typed segments without thoughts."""
    user_id = world["player"]["id"]
    virtual_loc = state["positions"][user_id]
    user_inventory = list((state.get("inventory") or {}).get(user_id, []))
    last_door_id: str | None = None
    valid_target = default_target if default_target in world.get("actors", {}) else None
    segments: list[dict] = []
    pending_volume: tuple[str, str | None, str] | None = None
    thoughts = private_thoughts if private_thoughts is not None else []
    raw_text = _remove_thoughts(raw_text, thoughts)

    def flush_pending_volume() -> None:
        nonlocal pending_volume
        if pending_volume is None:
            return
        _, vol_target, vol_text = pending_volume
        emote: dict = {"kind": "emote", "text": vol_text}
        if target := (vol_target or valid_target):
            emote["target"] = target
        segments.append(emote)
        pending_volume = None

    def add_speech(raw: str, *, uncertain: bool = False) -> None:
        nonlocal pending_volume
        cleaned = " ".join(raw.strip().split())
        if not cleaned:
            return
        vol_mode, vol_target = (
            (pending_volume[0], pending_volume[1]) if pending_volume else (None, None)
        )
        pending_volume = None
        segment: dict = {"kind": "say", "text": cleaned}
        if uncertain:
            segment["modality"] = "uncertain"
        if vol_mode:
            segment["volume"] = vol_mode
        if target := _speech_target(cleaned, world, valid_target or vol_target):
            segment["target"] = target
        segments.append(segment)

    def add_nonoccurring(text: str, modality: str) -> None:
        flush_pending_volume()
        segments.append(
            {
                "kind": "intention" if modality == "intended" else "narration",
                "text": " ".join(text.split()),
                "modality": modality,
            }
        )

    def modal_prefix(text: str) -> str | None:
        return next(
            (value for value, pattern in _MODAL_PREFIXES if pattern.match(text.strip())), None
        )

    def add_unmarked(text: str) -> None:
        if modality := modal_prefix(text):
            add_nonoccurring(text, modality)
        else:
            add_speech(text, uncertain=True)

    cursor = 0
    for match in _TOKEN_RE.finditer(raw_text):
        gap = raw_text[cursor : match.start()]
        cursor = match.end()
        spoken = match.group("speech") or match.group("curly_speech")
        if spoken is not None and (modality := modal_prefix(gap)):
            add_nonoccurring(gap + match.group(), modality)
            continue

        add_unmarked(gap)
        if tag := match.group("tag"):
            tag = tag.casefold()
            text = " ".join(match.group("tag_text").split())
            if not text:
                continue
            if tag == "thought":
                thoughts.append(text)
            elif tag in {"emotion", "intention", "narration", "ooc"}:
                flush_pending_volume()
                segments.append({"kind": tag, "text": text})
            elif tag == "performed":
                add_speech(text)
            else:
                add_nonoccurring(text, tag)
        elif action := match.group("action"):
            flush_pending_volume()
            if modality := modal_prefix(action):
                add_nonoccurring(action, modality)
                continue
            block_segs, virtual_loc, last_door_id, vol = _parse_action_block(
                action, world, virtual_loc, last_door_id, valid_target, user_inventory
            )
            if vol is not None:
                pending_volume = vol
            else:
                segments.extend(block_segs)
        elif spoken is not None:
            add_speech(spoken)

    if cursor < len(raw_text):
        add_unmarked(raw_text[cursor:])
    flush_pending_volume()

    return segments[:12]
