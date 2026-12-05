"""Local ADR-006 free-text delimiter parser.

Private thoughts inside `(...)` are stripped before segments leave this module so
they never affect fingerprints, storage, or provider contexts.
"""

from __future__ import annotations

import re
from unicodedata import category, normalize

_TOKEN_RE = re.compile(r"\(([^()]*)\)|\*([^*]+)\*|\"([^\"]+)\"|“([^”]+)”")
_CLAUSE_SPLIT_RE = re.compile(
    r"(?:\.\s+|[,;]+|\s+(?:rồi mới|rồi|và|sau đó|xong rồi|xong)\s+)",
    re.IGNORECASE,
)
_VOCATIVE_RE = re.compile(
    r"^\s*(?:(?:chào|này|nè|ê)\s+(?:(?:chị|anh|em|cô|bạn|cậu)\s+)?(?P<greet>[^\s,.:!?]+)(?:[,:!?]|\s|$)"
    r"|(?:(?:chị|anh|em|cô|bạn|cậu)\s+)?(?P<name>[^\s,.:!?]+)\s*(?:(?:ơi|à)\b|[,:]))",
    re.IGNORECASE,
)

_SUBJ = r"(?:(?:tôi|mình|em|anh|chị|tớ|bạn)\s+)?"
_ADV_ITEM = (
    r"(?:khẽ|nhẹ nhàng|nhẹ|từ từ|chầm chậm|chậm rãi|nhanh chóng|nhanh|"
    r"vội vàng|vội|rón rén|lặng lẽ|cẩn thận|lại|tiếp tục|"
    r"quay người|đứng dậy|bước tới|đi tới|tiến tới)"
)
_PRE_MOD = rf"{_SUBJ}(?:{_ADV_ITEM}\s+)*"
_POST_ADV = r"(?:\s+(?:nhẹ nhàng|nhẹ|chậm rãi|từ từ|nhanh|vội|thẳng|lại))*"
_MOVE_PREP = r"(?:\s+(?:về phía|ra khỏi|vào|sang|qua|tới|đến|ra|trong|ngoài|khỏi|phía|về))?"

_CLOSE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:đóng|khép)\b\s*(?P<rest>.+)$")
_OPEN_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:mở|đẩy|kéo|hé)\b\s*(?P<rest>.+)$")
_MOVE_RE = re.compile(
    rf"^{_PRE_MOD}(?P<verb>đi|bước|tiến|chạy|lách|chui|vào|sang|qua|tới|đến|ra|lên|xuống|về|quay lại|trở lại|rời)\b"
    rf"{_POST_ADV}{_MOVE_PREP}(?:\s+(?P<rest>.+))?$"
)
_INVITE_PREFIX_RE = re.compile(rf"^{_PRE_MOD}(?:mời|gọi|rủ|vẫy)\b\s*(?P<rest>.+)$")
_LOOK_RE = re.compile(rf"^{_PRE_MOD}(?:nhìn|quan sát)(?:\s+(?:quanh|xung quanh))?$")
_WAIT_RE = re.compile(rf"^{_PRE_MOD}(?:đợi|chờ)(?:\s+(?:một lúc|một chút|chút))?$")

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
        if re.search(rf"\b{re.escape(_fold(info['name']))}\b", folded) or re.search(
            rf"\b{re.escape(_fold(actor_id))}\b", folded
        ):
            return actor_id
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


def _match_physical_clause(
    clause: str,
    world: dict,
    virtual_loc: str,
    last_door_id: str | None,
) -> tuple[list[dict] | None, str, str | None]:
    cleaned = " ".join(normalize("NFC", clause).strip(" .!").split())
    lowered = cleaned.casefold()
    if not lowered:
        return None, virtual_loc, last_door_id
    if _LOOK_RE.fullmatch(lowered):
        return [{"kind": "look"}], virtual_loc, last_door_id
    if _WAIT_RE.fullmatch(lowered):
        return [{"kind": "wait"}], virtual_loc, last_door_id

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

    return None, virtual_loc, last_door_id


def _parse_action_block(
    block: str,
    world: dict,
    virtual_loc: str,
    last_door_id: str | None,
    default_target: str | None,
) -> tuple[list[dict], str, str | None]:
    clauses = [part.strip(" .!") for part in _CLAUSE_SPLIT_RE.split(block) if part.strip(" .!")]
    if not clauses:
        return [], virtual_loc, last_door_id
    cur_loc, cur_door = virtual_loc, last_door_id
    matched: list[list[dict] | None] = []
    for clause in clauses:
        physical, cur_loc, cur_door = _match_physical_clause(clause, world, cur_loc, cur_door)
        matched.append(physical)
    if not any(matched):
        segment: dict = {"kind": "emote", "text": " ".join(block.split())}
        if default_target:
            segment["target"] = default_target
        return [segment], virtual_loc, last_door_id
    segments: list[dict] = []
    for clause, physical in zip(clauses, matched, strict=True):
        if physical is not None:
            segments.extend(physical)
        else:
            segment = {"kind": "emote", "text": " ".join(clause.split())}
            if default_target:
                segment["target"] = default_target
            segments.append(segment)
    return segments, cur_loc, cur_door


def _speech_target(text: str, world: dict, default_target: str | None) -> str | None:
    if default_target:
        return default_target
    if match := _VOCATIVE_RE.match(text):
        name = match.group("greet") or match.group("name")
        return _match_actor(name, world)
    return None


def parse_free_text(
    raw_text: str, world: dict, state: dict, *, default_target: str | None = None
) -> list[dict]:
    """Parse free-form Vietnamese RP input into ordered typed segments without thoughts."""
    user_id = world["player"]["id"]
    virtual_loc = state["positions"][user_id]
    last_door_id: str | None = None
    valid_target = default_target if default_target in world.get("actors", {}) else None
    segments: list[dict] = []

    def add_speech(raw: str) -> None:
        cleaned = " ".join(raw.strip().split())
        if not cleaned:
            return
        segment: dict = {"kind": "say", "text": cleaned}
        if target := _speech_target(cleaned, world, valid_target):
            segment["target"] = target
        segments.append(segment)

    cursor = 0
    for match in _TOKEN_RE.finditer(raw_text):
        if match.start() > cursor:
            add_speech(raw_text[cursor : match.start()])
        cursor = match.end()
        if match.group(1) is not None:
            # Thought inside (...) is stripped locally and never recorded.
            continue
        if match.group(2) is not None:
            block_segs, virtual_loc, last_door_id = _parse_action_block(
                match.group(2), world, virtual_loc, last_door_id, valid_target
            )
            segments.extend(block_segs)
        else:
            spoken = match.group(3) if match.group(3) is not None else match.group(4)
            if spoken is not None:
                add_speech(spoken)

    if cursor < len(raw_text):
        add_speech(raw_text[cursor:])

    return segments[:12]
