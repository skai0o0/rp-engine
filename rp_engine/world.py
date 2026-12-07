"""Deterministic world projection (S1) and expression planning (S2).

Only the trusted service should retain snapshots and transcript. A provider gets
Cognition's scoped evidence or Expression's approved steps, never a snapshot.
"""

from __future__ import annotations

from copy import deepcopy
from itertools import pairwise
from unicodedata import normalize

from .acc import DEFAULT_ACC_LIMITS, compile_acc_stage, default_acc_config
from .config import load_engine_config, load_policy
from .contracts import segment_channel, segment_modality
from .decision import (
    arbitrate_speakers,
    check_world_truth_contradiction,
    compute_utility,
    record_belief_with_provenance,
    relationship_mood,
    resolve_physical_agency,
    sample_candidate_softmax,
)
from .development import developed_actor, ensure_development
from .entities import (
    MAX_REQUESTS,
    EntityProposalError,
    apply_entities,
    discovery_request,
    validate_entities,
)
from .knowledge import (
    character_appraisal_profile,
    genre_style_hint,
    is_valid_genre,
    reduce_post_cognition_appraisal,
    route_cognitive_knowledge,
)
from .lifecycle import ActionObserver
from .living import (
    LivingEventObserver,
    advance_living_world,
    advance_narrative,
    attend_event,
    ensure_living_state,
    interrupt_actor_activity,
    refresh_actor_attention,
    refresh_attention,
    resume_paused_activities,
    set_speaker_cooldown,
    update_goals,
)
from .memory import MemoryRanker, recent_witnessed_dialogue, retrieve_memories
from .plugins import default_plugins_config
from .questions import build_pre_retrieval_queries
from .simulation import ensure_simulation_state
from .worlds import load_world, resolve_world_for_scenario, scenario_doors, world_for_state

_INTENTS = ("acknowledge", "explain", "ask", "respond", "decline", "reassure", "listen")


class ProposalError(ValueError):
    """An invalid model proposal; no prospective changes have been made."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _world(world_id: str | None = None) -> dict:
    return load_world(world_id or "house")


def initial_state(
    scenario: str = "golden", world_id: str | None = None, genre: str | None = None
) -> dict:
    if genre is not None and not is_valid_genre(genre):
        raise ValueError("unknown_genre")
    world, resolved_world_id = resolve_world_for_scenario(scenario, world_id)
    user_id = world["player"]["id"]
    actors = world.get("actors", {})

    initial_activities = dict(world.get("initial_activities") or {})
    actor_status = {}
    for npc_id, cfg in actors.items():
        actor_status[npc_id] = str(cfg.get("initial_status") or "awake")
        if npc_id not in initial_activities and cfg.get("initial_activity"):
            initial_activities[npc_id] = cfg["initial_activity"]

    initial_goals = {}
    top_goals = world.get("initial_goals") or {}
    for npc_id, cfg in actors.items():
        raw_goals = top_goals.get(npc_id) or cfg.get("initial_goals") or []
        initial_goals[npc_id] = deepcopy(raw_goals)

    item_locations = {
        item_id: info["location"]
        for item_id, info in (world.get("items") or {}).items()
        if "location" in info
    }

    state = {
        "world_id": resolved_world_id,
        "scenario": scenario,
        "genre": genre or str(world.get("default_genre") or "slice_of_life"),
        "acc": default_acc_config(),
        "plugins": default_plugins_config(),
        "acc_runtime": {"counters": {}},
        "turn": 0,
        "clock_seconds": world["clock_seconds"],
        "positions": dict(world["positions"]),
        "discovered_locations": [world["positions"][user_id]],
        "doors": scenario_doors(world, scenario),
        "inventory": {user_id: []},
        "item_locations": item_locations,
        "actor_status": actor_status,
        "activities": initial_activities,
        "goals": initial_goals,
        "relationships": deepcopy(world["relationships"]),
        "facts": {},
        "claims": {},
        "knowledge": {actor: {} for actor in world["positions"]},
        "beliefs": deepcopy(world.get("initial_beliefs") or {actor: [] for actor in actors}),
        "memories": deepcopy(world.get("initial_memories") or {}),
        "memory_summaries": [],
        "open_questions": {actor: {} for actor in actors},
        "recent_log": [],
    }
    for fact_id, witnesses in (world.get("initial_facts") or {}).items():
        _record_fact(world, state, fact_id, "initial", witnesses)
    ensure_simulation_state(world, state)
    ensure_living_state(world, state)
    refresh_attention(world, state)
    ensure_development(world, state)
    return state


def _exits(world: dict, state: dict, location: str):
    for edge in world["edges"]:
        left, right = edge["ends"]
        if location not in (left, right):
            continue
        destination = right if left == location else left
        door_id = edge.get("door_id")
        yield destination, door_id, state["doors"][door_id] if door_id else "open"


def _passage(world: dict, state: dict, source: str, destination: str) -> str:
    return next(
        (status for loc, _, status in _exits(world, state, source) if loc == destination),
        "unreachable",
    )


def _present(world: dict, state: dict) -> list[str]:
    user = world["player"]["id"]
    here = state["positions"][user]
    return [actor for actor in world["actors"] if state["positions"][actor] == here]


def _perceive(
    world: dict,
    state: dict,
    speaker_loc: str,
    *,
    kind: str,
    target: str | None,
    event_id: str,
    volume: str = "normal",
    emitter_id: str | None = None,
) -> list[tuple[str, bool]]:
    """Return [(npc_id, audible_adjacent)] allowed to perceive this event."""
    positions = state["positions"]
    actor_status = state.get("actor_status") or {}
    receivers: list[tuple[str, bool]] = []
    for npc_id in world["actors"]:
        if npc_id == emitter_id:
            continue
        loc = positions[npc_id]
        status = actor_status.get(npc_id, "awake")
        if loc == speaker_loc:
            if status == "sleeping":
                if kind == "say" and volume == "shout":
                    actor_status[npc_id] = "awake"
                    state["attention"][npc_id]["alertness"] = 0.75
                    attend_event(state, npc_id, event_id, directed=True, salience=1.0)
                    receivers.append((npc_id, False))
                continue
            if kind == "say" and volume == "whisper" and target is not None and target != npc_id:
                continue
            if status == "busy" and target != npc_id and volume != "shout":
                continue
            salience = {"whisper": 0.45, "normal": 0.75, "shout": 1.0}[volume]
            if kind == "emote":
                salience = 0.55
            if attend_event(state, npc_id, event_id, directed=target == npc_id, salience=salience):
                receivers.append((npc_id, False))
        elif (
            kind == "say"
            and volume == "shout"
            and status != "sleeping"
            and _passage(world, state, speaker_loc, loc) == "open"
            and attend_event(state, npc_id, event_id, directed=target == npc_id, salience=0.85)
        ):
            receivers.append((npc_id, True))
    return receivers


def _npc_reply_audience(
    world: dict, state: dict, speaker_id: str, addressee: str, step_id: str
) -> list[str]:
    user = world["player"]["id"]
    speaker_loc = state["positions"][speaker_id]
    if speaker_loc != state["positions"][user]:
        # Preserve the direct-to-player channel of an admitted adjacent response.
        return [user]
    receivers = _perceive(
        world,
        state,
        speaker_loc,
        kind="say",
        target=addressee,
        event_id=step_id,
        emitter_id=speaker_id,
    )
    return [user, *(npc_id for npc_id, _ in receivers)]


def can_reuse_reply_audiences(base: dict, state: dict, expression: dict) -> bool:
    """Check a legacy plan before reusing its already-reduced state."""
    if expression.get("reply_perception_version") == 1 or not expression["steps"]:
        return True
    world = world_for_state(state)
    user = world["player"]["id"]
    # Normal speech only mutates attention. Keep those writes out of the saved plan.
    check_state = {**state, "attention": deepcopy(state.get("attention") or {})}
    for step in expression["steps"]:
        addressee = (step.get("pronouns") or {}).get("target_id", user)
        saved_audience = set(step.get("audience_ids") or [])
        try:
            allowed = _npc_reply_audience(
                world, check_state, step["speaker_id"], addressee, step["step_id"]
            )
        except KeyError:
            # Incomplete perception data cannot establish a legacy plan's authority.
            return False
        if not saved_audience.issubset(allowed):
            return False
        if step.get("disclosure") and addressee not in saved_audience:
            # A legacy step does not record whether it resolved a question. Reuse only
            # when there is no question delta to attribute to this unheard disclosure.
            previous_questions = (base.get("open_questions") or {}).get(addressee) or {}
            planned_questions = (state.get("open_questions") or {}).get(addressee) or {}
            if planned_questions != previous_questions:
                return False
    return True


def room_items_view(world: dict, state: dict) -> list[dict]:
    user = world["player"]["id"]
    here = state["positions"][user]
    items_cfg = world.get("items") or {}
    return [
        {"id": item_id, "name": items_cfg.get(item_id, {}).get("name", item_id)}
        for item_id, loc in (state.get("item_locations") or {}).items()
        if loc == here
    ]


def inventory_view(world: dict, state: dict) -> list[dict]:
    user = world["player"]["id"]
    items_cfg = world.get("items") or {}
    held = (state.get("inventory") or {}).get(user, [])
    return [
        {"id": item_id, "name": items_cfg.get(item_id, {}).get("name", item_id)} for item_id in held
    ]


def public_scene(state: dict) -> dict:
    world = world_for_state(state)
    here = state["positions"][world["player"]["id"]]
    seconds = state["clock_seconds"] % 86400
    return {
        "location": world["locations"][here]["name"],
        "exits": [
            {
                "id": destination,
                "label": world["locations"][destination]["name"],
                "door_id": door,
                "door_state": status,
            }
            for destination, door, status in _exits(world, state, here)
        ],
        "nearby": [
            {"id": actor, "name": world["actors"][actor]["name"]}
            for actor in _present(world, state)
        ],
        "clock": f"{seconds // 3600:02}:{seconds % 3600 // 60:02}:{seconds % 60:02}",
    }


def _fact_view(world: dict, fact_id: str) -> dict:
    definition = world["fact_catalog"][fact_id]
    return {"id": fact_id, "text": definition["text"], "truth_status": definition["truth_status"]}


def _record_fact(
    world: dict,
    state: dict,
    fact_id: str,
    source_id: str,
    witnesses: list[str],
    *,
    topic: str | None = None,
) -> None:
    definition = world["fact_catalog"][fact_id]
    is_claim = definition["truth_status"] == "unverified"
    # Tagged dialogue can only add a report or a record that the tagged act itself occurred.
    if topic is not None and not is_claim and definition.get("observed_topic") != topic:
        return
    records = state["claims"] if is_claim else state["facts"]
    view = _fact_view(world, fact_id)
    view.pop("id")
    records.setdefault(
        fact_id,
        {
            **view,
            "source_id": source_id,
            "witnesses": list(witnesses),
            **({"topic": topic} if topic is not None else {}),
        },
    )
    for actor in witnesses:
        state["knowledge"][actor].setdefault(
            fact_id,
            {
                "source_id": source_id,
                "acquisition": "initial"
                if source_id == "initial"
                else "heard_claim"
                if is_claim
                else "witnessed",
            },
        )


def _apply_schedule(
    world: dict, state: dict, previous_seconds: int, observe: LivingEventObserver | None = None
) -> None:
    # Autonomous fixture routes happen at the turn boundary, after all speech.
    for entry in world.get("schedule") or []:
        actor = entry["npc_id"]
        if not previous_seconds < entry["at"] <= state["clock_seconds"]:
            continue
        route = entry["route"]
        if state["positions"][actor] != route[0]:
            continue
        for source, destination in pairwise(route):
            if _passage(world, state, source, destination) != "open":
                break
            state["positions"][actor] = destination
            if observe:
                observe(
                    "living_move", actor, {"from_location": source, "target_id": destination}
                )


def _normalize_preset_text(text: str) -> str:
    return " ".join(normalize("NFC", text).split())


def project_turn(
    state: dict,
    segments: list[dict],
    *,
    branch_id: str | None = None,
    memory_ranker: MemoryRanker | None = None,
    action_observer: ActionObserver | None = None,
    living_events: bool = False,
) -> tuple[dict, dict]:
    """Run local actions in order, then scope actual events to each eligible NPC.

    Thoughts are skipped before IDs, time, state, evidence or transcript are
    touched. Speech after failed movement/opening is conservatively considered
    dependent until an independent look/wait or successful move resets it.
    """
    world = world_for_state(state)
    next_state = deepcopy(state)
    next_state["turn"] += 1
    ensure_simulation_state(world, next_state)
    ensure_living_state(world, next_state)
    refresh_attention(world, next_state)
    ensure_development(world, next_state)
    user = world["player"]["id"]
    positions = next_state["positions"]
    user_inv = next_state.setdefault("inventory", {}).setdefault(user, [])
    item_locs = next_state.setdefault(
        "item_locations",
        {
            iid: info["location"]
            for iid, info in (world.get("items") or {}).items()
            if "location" in info
        },
    )
    events, commit_events, transcript, user_entries = [], [], [], []
    entity_requests: list[dict] = []
    evidence = {actor: [] for actor in world["actors"]}
    blocked_by = None

    def system(text: str) -> None:
        transcript.append(
            {"role": "system", "speaker_id": "system", "speaker": "Hệ thống", "text": text}
        )

    def player_note(text: str) -> None:
        transcript.append(
            {
                "role": "user",
                "speaker_id": user,
                "speaker": world["player"]["name"],
                "kind": "user",
                "text": text,
            }
        )

    def complete_action(event: dict, target: str | None, witnesses: list[str]) -> None:
        if action_observer is not None:
            action_observer("after_action", event)
        commit_events.append(
            {
                "id": event["id"],
                "turn": next_state["turn"],
                "world_clock": next_state["clock_seconds"],
                "actor_id": user,
                "kind": event["kind"],
                "location": positions[user],
                "payload": {
                    **{key: event[key] for key in ("channel", "modality", "outcome")},
                    **({"target": target} if target is not None else {}),
                    **({"caused_by": event["caused_by"]} if "caused_by" in event else {}),
                },
                "witnesses": list(dict.fromkeys([user, *witnesses])),
            }
        )

    for segment in segments:
        kind = segment.get("kind")
        if not isinstance(kind, str) or kind == "thought" or segment.get("modality") == "thought":
            continue
        if kind in {"emotion", "intention"}:
            if text := segment.get("text"):
                player_note(text)
            continue
        if kind == "ooc":
            system("Lượt nhập vai không thực thi chỉ thị ngoài vai diễn.")
            continue
        if kind not in {"narration", "discover_entity"} and kind not in world["durations"]:
            continue
        channel = segment_channel(kind)
        modality = segment_modality(kind, segment.get("modality"))
        target = segment.get("target")
        here = positions[user]
        event = {
            "id": f"e{next_state['turn']}.{len(events) + 1}",
            "kind": kind,
            "channel": channel,
            "modality": modality,
            "outcome": "ok",
        }
        events.append(event)
        if kind == "narration" or not (
            modality == "performed" or (kind == "say" and modality == "claimed")
        ):
            event["outcome"] = "not_performed"
            if text := segment.get("text"):
                player_note(text)
            continue
        event_id = event["id"]
        duration = world["durations"].get(kind, 5)
        if action_observer is not None:
            action_observer("before_action", {"id": event_id, "kind": kind})

        if kind == "discover_entity":
            request = discovery_request(
                world, next_state, event_id, segment.get("text"), segment.get("entity_type"), here
            )
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
            elif request is None or len(entity_requests) >= MAX_REQUESTS:
                event["outcome"] = "unavailable"
                system("Bạn chưa tìm thấy thực thể đó trong khu vực này.")
            else:
                event["outcome"] = "pending_validation"
                entity_requests.append(request)
                # Later clauses cannot assume the player already entered a pending location.
                if request["entity_type"] == "location":
                    blocked_by = event_id
            next_state["clock_seconds"] += duration
            complete_action(event, None, [])
            continue

        if kind == "open":
            door = next(
                (
                    (door_id, status)
                    for _, door_id, status in _exits(world, next_state, here)
                    if door_id and door_id == target
                ),
                None,
            )
            if door is None:
                event["outcome"] = "unreachable"
                blocked_by = event_id
                system("Không có cửa đó ở đây.")
            elif door[1] == "locked":
                door_id, _ = door
                matching_key = next(
                    (
                        iid
                        for iid in user_inv
                        if (world.get("items") or {}).get(iid, {}).get("unlocks") == door_id
                    ),
                    None,
                )
                if matching_key is not None:
                    next_state["doors"][door_id] = "open"
                    blocked_by = None
                    name = world["doors"][door_id]["name"]
                    system(f"Bạn mở khóa và mở {name.lower()}.")
                else:
                    event["outcome"] = "locked"
                    blocked_by = event_id
                    system("Cửa đang khóa.")
            else:
                door_id, status = door
                next_state["doors"][door_id] = "open"
                blocked_by = None
                name = world["doors"][door_id]["name"]
                system(f"{name} đã mở." if status == "open" else f"Bạn mở {name.lower()}.")

        elif kind == "close":
            door = next(
                (
                    (door_id, status)
                    for _, door_id, status in _exits(world, next_state, here)
                    if door_id and door_id == target
                ),
                None,
            )
            if door is None or door[1] == "locked":
                event["outcome"] = "locked" if door else "unreachable"
                blocked_by = event_id
                system("Cửa đang khóa." if door else "Không có cửa đó ở đây.")
            else:
                door_id, status = door
                next_state["doors"][door_id] = "closed"
                blocked_by = None
                name = world["doors"][door_id]["name"]
                system(f"{name} đã đóng." if status == "closed" else f"Bạn đóng {name.lower()}.")

        elif kind == "move":
            status = _passage(world, next_state, here, target)
            if status == "open":
                positions[user] = target
                discovered = next_state.setdefault("discovered_locations", [here])
                if target not in discovered:
                    discovered.append(target)
                blocked_by = None
                system(f"Bạn đến {world['locations'][target]['name']}.")
            else:
                event["outcome"] = status
                if blocked_by:
                    event["caused_by"] = blocked_by
                blocked_by = event_id
                system(
                    "Bạn không thể đi qua cửa."
                    if status != "unreachable"
                    else "Không có lối đi trực tiếp đến đó."
                )

        elif kind == "take":
            item_cfg = (world.get("items") or {}).get(target) if isinstance(target, str) else None
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
            elif not item_cfg:
                event["outcome"] = "unreachable"
                blocked_by = event_id
                system("Không thấy vật phẩm đó.")
            elif target in user_inv:
                event["outcome"] = "already_held"
                system(f"Bạn đã cầm {item_cfg['name'].lower()} rồi.")
            elif item_locs.get(target) != here:
                event["outcome"] = "unreachable"
                blocked_by = event_id
                system("Không thấy vật phẩm đó ở đây.")
            else:
                del item_locs[target]
                user_inv.append(target)
                blocked_by = None
                system(f"Bạn nhặt {item_cfg['name'].lower()}.")

        elif kind == "drop":
            item_cfg = (world.get("items") or {}).get(target) if isinstance(target, str) else None
            if not item_cfg or target not in user_inv:
                event["outcome"] = "missing_item"
                system("Bạn không cầm vật phẩm đó.")
            else:
                user_inv.remove(target)
                item_locs[target] = here
                system(f"Bạn đặt {item_cfg['name'].lower()} xuống.")

        elif kind == "use":
            item_cfg = (world.get("items") or {}).get(target) if isinstance(target, str) else None
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
            elif not item_cfg or target not in user_inv:
                event["outcome"] = "missing_item"
                blocked_by = event_id
                system("Bạn chưa có vật phẩm đó.")
            else:
                unlocks = item_cfg.get("unlocks")
                matching_door = next(
                    (
                        door_id
                        for _, door_id, _ in _exits(world, next_state, here)
                        if door_id == unlocks
                    ),
                    None,
                )
                if matching_door is None:
                    event["outcome"] = "unreachable"
                    blocked_by = event_id
                    system("Không thể dùng vật phẩm đó ở đây.")
                else:
                    door_name = world["doors"][matching_door]["name"]
                    blocked_by = None
                    if next_state["doors"].get(matching_door) == "locked":
                        next_state["doors"][matching_door] = "closed"
                        system(f"Bạn mở khóa {door_name.lower()}.")
                    else:
                        system(f"{door_name} không bị khóa.")

        elif kind == "invite":
            actor = world["actors"].get(target) if isinstance(target, str) else None
            remote = positions.get(target) if actor else None
            if not actor or (
                remote != here and _passage(world, next_state, here, remote) != "open"
            ):
                event["outcome"] = "unreachable"
                system("Không thể mời người đó từ đây.")
            else:
                event["outcome"] = "accepted" if actor["accepts_invites"] else "declined"
                if actor["accepts_invites"]:
                    positions[target] = here
                evidence[target].append({**event, "target": target})
                action = "nhận lời mời" if actor["accepts_invites"] else "từ chối lời mời"
                system(f"{actor['name']} {action}.")

        elif kind == "interact":
            text = segment.get("text")
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
                complete_action(event, target, [])
                continue
            if not isinstance(text, str) or not text.strip():
                event["outcome"] = "empty"
                complete_action(event, target, [])
                continue
            present_actors = _present(world, next_state)
            if not isinstance(target, str) or target not in present_actors:
                event["outcome"] = "unreachable"
                system("Người đó không có mặt ở đây.")
                complete_action(event, target, [])
                continue
            resolution = resolve_physical_agency(
                world,
                next_state,
                target,
                text,
                evidence=[{"text": text}, *evidence.get(target, [])],
            )
            event["requires_resolution"] = True
            event["resolution_action"] = resolution["resolution_action"]
            event["outcome"] = resolution["outcome"]
            transcript.append(
                {
                    "role": "user",
                    "speaker_id": user,
                    "speaker": world["player"]["name"],
                    "kind": "action",
                    "text": text,
                }
            )
            if resolution["permission_status"] == "denied":
                system(f"{world['actors'][target]['name']} lùi lại, tránh khỏi cử chỉ của bạn.")
            elif not resolution["accepted"]:
                system(
                    f"{world['actors'][target]['name']} khựng lại, chưa tỏ rõ sự đồng ý trước cử chỉ của bạn."
                )
            witnesses = [
                npc_id
                for npc_id, _ in _perceive(
                    world, next_state, here, kind="interact", target=target, event_id=event_id
                )
            ]
            user_entries.append(
                {"kind": "emote", "text": text, "witnesses": witnesses, "location": here}
            )
            for actor in witnesses:
                scoped = {
                    **event,
                    "text": text,
                    "direct": actor == target,
                    "resolution_accepted": resolution["accepted"],
                    "extra_forbidden": list(resolution["forbidden_outcomes"]),
                }
                evidence[actor].append(scoped)

        elif kind == "say":
            text = segment.get("text")
            volume = segment.get("volume") or "normal"
            if volume not in {"whisper", "normal", "shout"}:
                volume = "normal"
            if modality:
                event["modality"] = modality
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
                complete_action(event, target, [])
                continue
            if not isinstance(text, str) or not text.strip():
                event["outcome"] = "empty"
                complete_action(event, target, [])
                continue
            receivers = _perceive(
                world, next_state, here, kind="say", target=target, volume=volume, event_id=event_id
            )
            present_actors = _present(world, next_state)
            if (
                target is not None
                and target not in present_actors
                and not any(npc_id == target for npc_id, _ in receivers)
            ):
                event["outcome"] = "unreachable"
                system("Người được gọi không có mặt.")
                complete_action(event, target, [])
                continue
            transcript_entry: dict = {
                "role": "user",
                "speaker_id": user,
                "speaker": world["player"]["name"],
                "text": text,
            }
            if modality:
                transcript_entry["modality"] = modality
            transcript.append(transcript_entry)
            witnesses = [npc_id for npc_id, _ in receivers]
            user_entries.append(
                {
                    "kind": "say",
                    "text": text,
                    "witnesses": list(witnesses),
                    "location": here,
                    **({"event_id": event_id} if living_events else {}),
                    **({"modality": modality} if modality else {}),
                }
            )
            topic = segment.get("topic")
            topic_rule = world.get("topics", {}).get(topic) if isinstance(topic, str) else None
            # A claim may be heard, but only a performed preset can trigger its effects.
            if (
                modality != "performed"
                or topic_rule is None
                or topic_rule["target"] != target
                or _normalize_preset_text(topic_rule["text"]) != _normalize_preset_text(text)
            ):
                topic, topic_rule = None, {}
            for fact_id in topic_rule.get("records", []):
                _record_fact(world, next_state, fact_id, event_id, [user, *witnesses], topic=topic)
            for actor, changes in topic_rule.get("adjust", {}).items():
                if actor in witnesses:
                    relationship = next_state["relationships"][actor]
                    actor_emo = next_state.setdefault("emotions", {}).setdefault(actor, {})
                    user_edge = next_state.setdefault("relationship_graph", {}).setdefault(
                        f"{actor}->{user}", {}
                    )
                    for field, adjustment in changes.items():
                        relationship[field] = round(
                            min(1.0, max(0.0, relationship[field] + adjustment)), 2
                        )
                        if field in actor_emo:
                            actor_emo[field] = relationship[field]
                        if field == "trust":
                            user_edge["trust"] = relationship[field]
            conflict_truth = (
                check_world_truth_contradiction(world, text) if not topic_rule else None
            )
            if modality == "claimed" or conflict_truth:
                next_state["claims"].setdefault(
                    f"claim_{event_id}",
                    {
                        "text": text,
                        "truth_status": "unverified",
                        "source_id": event_id,
                        "witnesses": [user, *witnesses],
                        "world_truth_conflict": conflict_truth,
                    },
                )
                for actor in witnesses:
                    record_belief_with_provenance(
                        world,
                        next_state,
                        actor,
                        text,
                        source=event_id,
                        source_chain=[user],
                        confidence=0.35,
                        evidence_ids=[event_id],
                    )
            duration = topic_rule.get("duration", duration)
            for actor, adj in receivers:
                scoped = {
                    **event,
                    "text": text,
                    "volume": volume,
                    "direct": target in (None, actor),
                    **({"audible_adjacent": True} if adj else {}),
                }
                if modality:
                    scoped["modality"] = modality
                if topic is not None:
                    scoped["topic"] = topic
                evidence[actor].append(scoped)

        elif kind == "emote":
            text = segment.get("text")
            if blocked_by:
                event.update(outcome="blocked", caused_by=blocked_by)
                complete_action(event, target, [])
                continue
            if not isinstance(text, str) or not text.strip():
                event["outcome"] = "empty"
                complete_action(event, target, [])
                continue
            witnesses = _present(world, next_state)
            if target is not None and target not in witnesses:
                event["outcome"] = "unreachable"
                system("Người được nhắc đến không có mặt.")
                complete_action(event, target, [])
                continue
            transcript.append(
                {
                    "role": "user",
                    "speaker_id": user,
                    "speaker": world["player"]["name"],
                    "kind": "action",
                    "text": text,
                }
            )
            perceiving = [
                npc_id
                for npc_id, _ in _perceive(
                    world, next_state, here, kind="emote", target=target, event_id=event_id
                )
            ]
            user_entries.append(
                {"kind": "emote", "text": text, "witnesses": list(perceiving), "location": here}
            )
            for actor in perceiving:
                scoped = {**event, "text": text, "direct": target in (None, actor)}
                evidence[actor].append(scoped)

        elif kind in ("look", "wait"):
            blocked_by = None
            system("Bạn quan sát xung quanh." if kind == "look" else "Bạn đợi một lúc.")

        next_state["clock_seconds"] += duration
        ev_witnesses = [user, *_present(world, next_state)]
        if (kind == "say" and event.get("outcome") == "ok") or (
            kind == "interact" and event.get("outcome") in {"accepted", "resisted", "unconfirmed"}
        ):
            ev_witnesses = list(dict.fromkeys([user, *witnesses]))
        elif kind == "emote":
            ev_witnesses = perceiving
        elif kind == "invite" and isinstance(target, str) and target in world["actors"]:
            ev_witnesses = list(dict.fromkeys([user, target, *_present(world, next_state)]))
        elif living_events and event.get("outcome") == "ok":
            ev_witnesses = [
                npc_id
                for npc_id, _ in _perceive(
                    world, next_state, positions[user], kind="emote", target=None, event_id=event_id
                )
            ]
        complete_action(event, target, ev_witnesses)

    living_count = 0

    def observe_living(kind: str, actor_id: str, payload: dict) -> None:
        nonlocal living_count
        living_count += 1
        event_id = f"l{next_state['turn']}.{living_count}"
        location = positions[actor_id]
        if kind != "living_move":
            refresh_actor_attention(next_state, actor_id)
        listeners = _perceive(
            world, next_state, location, kind="emote", target=None,
            event_id=event_id, emitter_id=actor_id,
        )
        witnesses = [actor_id, *(npc_id for npc_id, _ in listeners)]
        if positions[user] == location:
            witnesses.append(user)
            if kind == "living_move":
                name = world["actors"][actor_id]["name"]
                system(f"{name} đến {world['locations'][location]['name']}.")
        commit_events.append({
            "id": event_id, "kind": kind, "actor_id": actor_id, "location": location,
            "turn": next_state["turn"], "world_clock": next_state["clock_seconds"],
            "payload": {"channel": "action", "modality": "performed", "outcome": "ok", **payload},
            "witnesses": witnesses,
        })

    living_observer = observe_living if living_events else None
    _apply_schedule(world, next_state, state["clock_seconds"], observe=living_observer)
    advance_living_world(world, next_state, state["clock_seconds"], observe=living_observer)
    addressed_npcs = {
        npc_id for npc_id, evs in evidence.items() if any(ev.get("direct") for ev in evs)
    }
    for npc_id in addressed_npcs:
        interrupt_actor_activity(next_state, npc_id, reason="addressed")
    resume_paused_activities(next_state, exclude_ids=addressed_npcs)
    update_goals(world, next_state)
    if opportunity := advance_narrative(world, next_state, state["clock_seconds"], events):
        system(opportunity["text"])
        commit_events.append({
            "id": f"director:t{next_state['turn']}", "turn": next_state["turn"],
            "world_clock": next_state["clock_seconds"], "actor_id": "system",
            "kind": "narrative_opportunity", "location": opportunity["location"],
            "payload": {"opportunity_id": opportunity["id"]},
            "witnesses": [user, *_present(world, next_state)],
        })
    actors, options = _scope(world, next_state, evidence, memory_ranker=memory_ranker)
    memory_ids = {actor["npc_id"]: [m["id"] for m in actor["memories"]] for actor in actors}
    context: dict = {"events": events, "actors": actors}
    if entity_requests:
        context["entity_requests"] = entity_requests
    knowledge_meta: dict = {}
    acc_cog_meta: dict = {}
    if actors:
        scoped_evidence = {actor["npc_id"]: actor["evidence"] for actor in actors}
        routed = route_cognitive_knowledge(
            world, next_state, scoped_evidence, genre_id=next_state.get("genre")
        )
        for actor in actors:
            npc_id = actor["npc_id"]
            actor["appraisal_profile"] = character_appraisal_profile(
                developed_actor(world, next_state, npc_id)
            )
            refs = routed["per_actor_reference_ids"].get(npc_id, [])
            if refs:
                actor["reference_ids"] = refs
            if appraisal := routed["per_actor_appraisals"].get(npc_id):
                actor["appraisal"] = appraisal
        if routed.get("bundle"):
            context["reference_knowledge"] = routed["bundle"]
        knowledge_meta = {
            "knowledge_version": routed["knowledge_version"],
            "policy_version": routed["policy_version"],
            "genre": routed["genre_id"],
            "retrieved_reference_ids": routed["retrieved_reference_ids"],
            "per_actor_reference_ids": routed["per_actor_reference_ids"],
            "appraisals": routed["per_actor_appraisals"],
            "reference_tokens_est": routed["tokens_est"],
        }
        if (next_state.get("acc") or {}).get("enabled"):
            auth_by_actor: dict[str, dict] = {}
            acc_limits = (next_state.get("acc") or {}).get("limits") or {}
            max_scan = int(acc_limits.get("max_scan_events", DEFAULT_ACC_LIMITS["max_scan_events"]))
            for actor in actors:
                npc_id = actor["npc_id"]
                ev_slice = list(actor.get("evidence", []))[-max_scan:]
                text_bits = [str(ev.get("text", "")) for ev in ev_slice if ev.get("text")]
                text_bits.extend(
                    str(m.get("content", "")) for m in actor.get("memories", []) if m.get("content")
                )
                entities = (
                    {npc_id}
                    | set((next_state.get("knowledge") or {}).get(npc_id, {}).keys())
                    | {str(f.get("id", "")) for f in actor.get("facts", [])}
                    | {str(b.get("id", "")) for b in actor.get("beliefs", [])}
                )
                auth_by_actor[npc_id] = {
                    "text": " ".join(text_bits),
                    "entities": entities,
                    "location": next_state["positions"].get(npc_id, ""),
                }
            compiled_cog = compile_acc_stage(
                world,
                next_state,
                stage="cognition",
                authorized_by_actor=auth_by_actor,
                branch_id=branch_id,
            )
            for actor in actors:
                if acc_items := compiled_cog["per_actor"].get(actor["npc_id"]):
                    actor["acc_context"] = acc_items
            acc_cog_meta = {
                k: compiled_cog[k]
                for k in (
                    "enabled",
                    "mode",
                    "profile_version",
                    "active_entry_ids",
                    "trace",
                    "tokens_est",
                    "context_hash",
                    "cognition_hash",
                    "next_counters",
                    "updated_counters",
                )
            }
    next_state["_turn"] = {
        "options": options,
        "transcript": transcript,
        "user_entries": user_entries,
        "memory_ids": memory_ids,
        "commit_events": commit_events,
        "knowledge": knowledge_meta,
        "acc_cognition": acc_cog_meta,
        "entity_requests": entity_requests,
    }
    return next_state, context


def _matches(room_event: dict, reaction: dict, knowledge: dict) -> bool:
    return (
        room_event.get("topic") == reaction["topic"]
        and (not reaction.get("direct") or room_event["direct"])
        and reaction.get("requires_unknown") not in knowledge
        and all(fact_id in knowledge for fact_id in reaction.get("fact_ids", []))
    )


def _scope(
    world: dict, state: dict, evidence: dict, *, memory_ranker: MemoryRanker | None = None
) -> tuple[list[dict], dict]:
    user = world["player"]["id"]
    opts = {}
    for npc_id, items in evidence.items():
        visible = state["positions"][npc_id] == state["positions"][user]
        per_actor = []
        for item in reversed(items):
            if item["kind"] == "invite":
                if item["outcome"] == "declined" or visible:
                    declined = item["outcome"] == "declined"
                    per_actor.append(
                        {
                            "intent": "decline" if declined else "acknowledge",
                            "evidence_id": item["id"],
                            "priority": 0,
                            "is_preset": True,
                            "directly_addressed": True,
                            "cue": "Từ chối lời mời; không đi theo."
                            if declined
                            else "Xác nhận đã nhận lời mời.",
                            "forbidden_outcomes": [
                                "accept_invitation" if declined else "decline_invitation"
                            ],
                        }
                    )
                continue
            if not visible and not item.get("audible_adjacent"):
                continue
            matching = (
                [
                    r
                    for r in world.get("reactions", [])
                    if r["npc_id"] == npc_id and _matches(item, r, state["knowledge"][npc_id])
                ]
                if item["kind"] == "say"
                else []
            )
            if matching:
                per_actor.extend(
                    {
                        **rule,
                        "evidence_id": item["id"],
                        "is_preset": True,
                        "directly_addressed": True,
                    }
                    for rule in matching
                )
            elif item["direct"] or item.get("topic") not in world.get("topics", {}):
                # No automatic semantic lookup or authority for arbitrary speech/emotes/interactions.
                heard = {
                    "event_id": item["id"],
                    "speaker_id": user,
                    "text": item["text"] if len(item["text"]) <= 400 else item["text"][:399] + "…",
                }
                direct = bool(item["direct"])
                extra_forbidden = list(item.get("extra_forbidden") or [])
                intents = (
                    ("decline", "respond", "reassure")
                    if item["kind"] == "interact" and not item.get("resolution_accepted", True)
                    else (
                        "respond",
                        "acknowledge",
                        "ask",
                        "explain",
                        "reassure",
                        "listen",
                        "decline",
                    )
                )
                per_actor.extend(
                    {
                        "intent": intent,
                        "evidence_id": item["id"],
                        "heard_speech": heard,
                        "is_preset": False,
                        "directly_addressed": direct,
                        "priority": 1 if direct else -1,
                        **({"forbidden_outcomes": extra_forbidden} if extra_forbidden else {}),
                    }
                    for intent in intents
                )
        if per_actor:
            opts[npc_id] = per_actor

    for npc_id, per_actor in list(opts.items()):
        supported = []
        for option in per_actor:
            after = option.get("after")
            if not after or any(
                _supports(other, option) for other in opts.get(after["npc_id"], [])
            ):
                supported.append(option)
        if supported:
            opts[npc_id] = sorted(supported, key=lambda option: -option.get("priority", 1))
        else:
            del opts[npc_id]

    actors = []
    for npc_id, per_actor in opts.items():
        fact_ids = sorted(
            {fact_id for option in per_actor for fact_id in option.get("fact_ids", [])}
        )
        query_parts = build_pre_retrieval_queries(world, state, npc_id, evidence[npc_id])
        query_text = " | ".join(query_parts)
        memories = retrieve_memories(
            world, state, npc_id, query_text, limit=5, recent_limit=2, ranker=memory_ranker
        )
        beliefs = [
            {
                "id": b["id"],
                "proposition": b["proposition"],
                "confidence": b["confidence"],
                "truth_status": b["truth_status"],
            }
            for b in (state.get("beliefs") or {}).get(npc_id, [])
        ]
        open_qs = [
            {"id": qid, "text": q["text"]}
            for qid, q in (state.get("open_questions", {}).get(npc_id) or {}).items()
            if q.get("status") == "open"
        ]
        goals = [
            {"id": g["id"], "text": g["text"], "priority": g.get("priority", 0.5)}
            for g in (state.get("goals") or {}).get(npc_id, [])
            if g.get("status") == "active"
        ]
        actor_entry = {
            "npc_id": npc_id,
            "name": world["actors"][npc_id]["name"],
            "directly_addressed": any(opt.get("directly_addressed", True) for opt in per_actor),
            "relationship": deepcopy(state["relationships"][npc_id]),
            "attention": deepcopy(state["attention"][npc_id]),
            "habits": deepcopy(state["character_development"][npc_id]["habits"]),
            "boundaries": list(world["actors"][npc_id].get("boundaries") or []),
            "memories": memories,
            "beliefs": beliefs,
            "open_questions": open_qs,
            "evidence": evidence[npc_id],
            "facts": [_fact_view(world, fact_id) for fact_id in fact_ids],
            "options": [
                {
                    "intent": option["intent"],
                    "evidence_ids": [option["evidence_id"]],
                    "fact_ids": list(option.get("fact_ids", [])),
                    **(
                        {"after": {key: option["after"][key] for key in ("npc_id", "intent")}}
                        if option.get("after")
                        else {}
                    ),
                }
                for option in per_actor
            ],
        }
        actor_emo = {
            k: v
            for k, v in ((state.get("emotions") or {}).get(npc_id) or {}).items()
            if k in ("anger", "concern", "curiosity") or float(v) >= 0.25
        }
        actor_needs = {
            k: v
            for k, v in ((state.get("needs") or {}).get(npc_id) or {}).items()
            if float(v) >= 0.45
        }
        if actor_emo:
            actor_entry["emotions"] = actor_emo
        if actor_needs:
            actor_entry["needs"] = actor_needs
        if goals:
            actor_entry["goals"] = goals
        actors.append(actor_entry)
    return actors, deepcopy(opts)


def _supports(prerequisite: dict, option: dict) -> bool:
    after = option["after"]
    return (
        prerequisite["intent"] == after["intent"]
        and prerequisite.get("topic") == after["topic"]
        and prerequisite["evidence_id"] == option["evidence_id"]
    )


def mock_proposal(context: dict) -> dict:
    """Choose each actor's highest-ranked local option, using only scoped context."""
    candidates = []
    for actor in context["actors"]:
        if not actor["options"]:
            continue
        option = actor["options"][0]
        candidates.append(
            {
                "npc_id": actor["npc_id"],
                "intent": option["intent"],
                "evidence_ids": list(option["evidence_ids"]),
                "fact_ids": list(option["fact_ids"]),
            }
        )
    proposals = [
        {
            **request,
            "connected_to": [request["parent"]] if request["entity_type"] == "location" else [],
        }
        for request in context.get("entity_requests", [])
    ]
    return {"candidates": candidates, **({"entity_proposals": proposals} if proposals else {})}


def _select(proposal: dict, options: dict) -> list[tuple[str, dict, dict]]:
    selected = {}
    candidate_by_actor = {}
    candidates = proposal.get("candidates") if isinstance(proposal, dict) else None
    if not isinstance(candidates, list):
        raise ProposalError("invalid_proposal")
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ProposalError("invalid_proposal")
        actor = candidate.get("npc_id")
        if not isinstance(actor, str) or actor not in options:
            raise ProposalError("unknown_speaker")
        if actor in selected:
            raise ProposalError("duplicate_speaker")
        intent = candidate.get("intent")
        if intent not in _INTENTS:
            raise ProposalError("invalid_intent")
        evidence_ids = candidate.get("evidence_ids")
        fact_ids = candidate.get("fact_ids")
        if not isinstance(evidence_ids, list) or not all(
            isinstance(ref, str) for ref in evidence_ids
        ):
            raise ProposalError("invalid_evidence")
        if not isinstance(fact_ids, list) or not all(isinstance(ref, str) for ref in fact_ids):
            raise ProposalError("invalid_fact")
        if (
            not evidence_ids
            or len(set(evidence_ids)) != len(evidence_ids)
            or not set(evidence_ids) <= {option["evidence_id"] for option in options[actor]}
        ):
            raise ProposalError("invalid_evidence")
        matching = [
            option
            for option in options[actor]
            if option["intent"] == intent and option["evidence_id"] in evidence_ids
        ]
        if not matching:
            raise ProposalError("invalid_intent")
        if len(set(fact_ids)) != len(fact_ids):
            raise ProposalError("invalid_fact")
        match = next(
            (option for option in matching if set(fact_ids) == set(option.get("fact_ids", []))),
            None,
        )
        if match is None:
            raise ProposalError("invalid_fact")
        selected[actor] = match
        candidate_by_actor[actor] = candidate

    # Dependencies, not proposal order, determine which public speaker goes first.
    result, completed = [], set()
    pending = sorted(selected, key=lambda actor: (-selected[actor].get("priority", 1), actor))
    while pending:
        for actor in pending:
            option = selected[actor]
            after = option.get("after")
            if after:
                prerequisite = selected.get(after["npc_id"])
                if not prerequisite or not _supports(prerequisite, option):
                    raise ProposalError("missing_prerequisite")
                if after["npc_id"] not in completed:
                    continue
            pending.remove(actor)
            completed.add(actor)
            result.append((actor, option, candidate_by_actor[actor]))
            break
        else:
            raise ProposalError("cyclic_prerequisite")
    return result


def validate_cognition(projected: dict, proposal: dict) -> None:
    _select(proposal, projected["_turn"]["options"])
    _entity_additions(projected, proposal)


def _entity_additions(projected: dict, proposal: dict) -> dict:
    try:
        return validate_entities(
            world_for_state(projected),
            projected,
            projected["_turn"].get("entity_requests") or [],
            proposal.get("entity_proposals", []),
        )
    except EntityProposalError as exc:
        raise ProposalError(str(exc)) from exc


def _queued_reply_context(
    world: dict, state: dict, speaker_id: str, target_id: str, step: dict
) -> None:
    target = world["player"] if target_id == world["player"]["id"] else world["actors"][target_id]
    step["pronouns"]["target_name"] = target["name"]
    edge = (state.get("relationship_graph") or {}).get(f"{speaker_id}->{target_id}") or {}
    if edge.get("tension", 0.0) >= 0.60 or edge.get("trust", 0.5) < 0.35:
        hint = "Giữ ý và khoảng cách."
    elif edge.get("familiarity", 0.0) >= 0.70 and edge.get("affinity", 0.0) >= 0.55:
        hint = "Thân tình, tự nhiên."
    else:
        hint = "Điềm đạm, giữ chừng mực."
    step["relationship_mood"] = hint


def _build_reply_step(
    world: dict, state: dict, npc_id: str, option: dict, candidate: dict,
    d_meta: dict, step_id: str, *, memory_ranker: MemoryRanker | None = None,
    queued: bool = False,
) -> dict:
    actor = developed_actor(world, state, npc_id)
    intent = option["intent"]
    allow_multi_intent = bool(
        (load_policy("decision_rules").get("social_arbiter") or {}).get(
            "allow_multi_intent_blending", True
        )
    )
    genre_style = genre_style_hint(state.get("genre"))
    user = world["player"]["id"]
    present = _present(world, state)
    if option.get("is_preset", True):
        addressee = option.get("address", user)
    else:
        raw_target = candidate.get("target_id", user)
        addressee = (
            raw_target
            if raw_target == user or (raw_target in present and raw_target != npc_id)
            else user
        )
    self_term, other_term = actor["pronouns"].get(addressee, actor["pronouns"]["default"])
    audience = _npc_reply_audience(world, state, npc_id, addressee, step_id)
    fact_ids = option.get("fact_ids", [])
    step = {
        "step_id": step_id,
        "speaker_id": npc_id,
        "speaker": actor["name"],
        "intent": intent,
        "genre": state.get("genre", "slice_of_life"),
        "genre_style": genre_style,
        "voice": actor["voice"],
        "audience_ids": audience,
        "pronouns": {"target_id": addressee, "self_term": self_term, "other_term": other_term},
        "facts": [_fact_view(world, fact_id) for fact_id in fact_ids],
    }
    sec_intent = candidate.get("secondary_intent", "none")
    if allow_multi_intent and sec_intent in _INTENTS and sec_intent != intent:
        step["secondary_intent"] = sec_intent
    for key in ("cue", "heard_speech"):
        if key in option:
            step[key] = deepcopy(option[key])
    forbidden = list(option.get("forbidden_outcomes") or [])
    for outcome in d_meta["extra_forbidden"]:
        if outcome not in forbidden:
            forbidden.append(outcome)
    if forbidden:
        step["forbidden_outcomes"] = forbidden
    if not queued and not option.get("is_preset", True):
        if cue := str(candidate.get("cue", "")).strip()[:240]:
            step["cue"] = cue
        step["relationship_mood"] = relationship_mood(state["relationships"][npc_id])
        query_text = (option.get("heard_speech") or {}).get("text", "")
        step_memories = [
            mem["content"]
            for mem in retrieve_memories(
                world, state, npc_id, query_text, limit=3, recent_limit=1, ranker=memory_ranker
            )
        ]
        if step_memories:
            step["memories"] = step_memories
        recent = recent_witnessed_dialogue(state, npc_id, limit=4)
        if recent:
            step["recent_dialogue"] = recent
    if queued:
        _queued_reply_context(world, state, npc_id, addressee, step)
        step["_known_fact_ids"] = sorted(state["knowledge"][npc_id])
    if question := option.get("open_question"):
        state["open_questions"][npc_id][question["id"]] = {
            "text": question["text"],
            "status": "open",
        }
    if disclosure := option.get("disclosure"):
        step["disclosure"] = disclosure
        if terms := option.get("disclosure_terms"):
            step["disclosure_terms"] = list(terms)
        for fact_id in fact_ids:
            for listener in audience:
                state["knowledge"][listener].setdefault(
                    fact_id,
                    {
                        "source_id": step_id,
                        "speaker_id": npc_id,
                        "acquisition": "heard_directly",
                        "confidence": 0.95,
                    },
                )
        if memory_id := option.get("remember_as"):
            state["memories"].setdefault(
                memory_id, {"source_id": step_id, "witnesses": [*audience, npc_id]}
            )
        if addressee in audience and (question_id := option.get("resolve_question")):
            questions = state["open_questions"][addressee]
            questions[question_id]["status"] = "resolved"
            followup = option["followup_question"]
            questions[followup["id"]] = {"text": followup["text"], "status": "open"}
    if not option.get("directly_addressed", True):
        cooldown_s = int(
            (load_engine_config().get("decision") or {}).get("speaker_cooldown_seconds", 30)
        )
        set_speaker_cooldown(state, npc_id, cooldown_s)
    return step


def plan_turn(
    projected: dict,
    context: dict,
    proposal: dict,
    *,
    exclude_action_ids: list[str] | set[str] | None = None,
    decision_seed: int | None = None,
    decision_temperature: float | None = None,
    memory_ranker: MemoryRanker | None = None,
    defer_dialogue: bool = False,
) -> tuple[dict, dict]:
    """Validate the proposal against S1 authority; determine prospective S2.

    The provider-facing context is not an authorization source. Its options can
    be edited or redacted without expanding what S1 will let a speaker do.
    """
    world = world_for_state(projected)
    turn = projected.get("_turn")
    if turn is None:
        raise ValueError("plan_turn requires a projected turn")
    selected = _select(proposal, turn["options"])
    additions = _entity_additions(projected, proposal)
    state = deepcopy(projected)
    del state["_turn"]
    turn_knowledge = deepcopy(turn.get("knowledge") or {})

    dec_cfg = load_engine_config().get("decision") or {}
    eff_temp = float(
        decision_temperature
        if decision_temperature is not None
        else dec_cfg.get("temperature", 0.05)
    )
    eff_gap = float(dec_cfg.get("max_utility_gap", 0.15))
    excludes = set(exclude_action_ids or ())
    decision_meta: dict = {}
    if excludes or decision_seed is not None:
        reranked: list[tuple[str, dict, dict]] = []
        used_prereq_actors = {opt["after"]["npc_id"] for _, opt, _ in selected if opt.get("after")}
        for npc_id, option, candidate in selected:
            act_id = f"{npc_id}:{option['intent']}"
            if (
                act_id in excludes
                and not option.get("is_preset", True)
                and not option.get("after")
                and npc_id not in used_prereq_actors
            ):
                pool_opts = [
                    opt
                    for opt in (turn["options"].get(npc_id) or [])
                    if not opt.get("is_preset", True)
                    and not opt.get("after")
                    and opt["evidence_id"] in candidate.get("evidence_ids", [])
                ]
                alt_opts = [o for o in pool_opts if f"{npc_id}:{o['intent']}" not in excludes]
                if alt_opts:
                    open_cnt = sum(
                        1
                        for q in (state.get("open_questions", {}).get(npc_id) or {}).values()
                        if q.get("status") == "open"
                    )
                    scored_opts = []
                    for opt in alt_opts:
                        base_u = compute_utility(
                            developed_actor(world, state, npc_id),
                            candidate.get("scores"),
                            directly_addressed=bool(opt.get("directly_addressed", True)),
                            open_questions_count=open_cnt,
                        )
                        scored_opts.append(
                            {
                                "action_id": f"{npc_id}:{opt['intent']}",
                                "utility": base_u,
                                "option": opt,
                            }
                        )
                    chosen_row, sample_meta = sample_candidate_softmax(
                        scored_opts,
                        temperature=eff_temp,
                        max_gap=eff_gap,
                        seed=decision_seed,
                        exclude_action_ids=excludes,
                    )
                    new_opt = chosen_row["option"]
                    new_cand = {**candidate, "intent": new_opt["intent"]}
                    reranked.append((npc_id, new_opt, new_cand))
                    decision_meta[npc_id] = sample_meta
                    continue
            reranked.append((npc_id, option, candidate))
        selected = reranked

    if defer_dialogue:
        arbitrated, decision_trace = [], []
    else:
        arbitrated, decision_trace = arbitrate_speakers(
            world,
            state,
            selected,
            actor_memory_ids=turn.get("memory_ids") or {},
            actor_reference_ids=turn_knowledge.get("per_actor_reference_ids"),
        )
    post_appraisals = dict(turn_knowledge.get("post_appraisals") or {})
    user = world["player"]["id"]
    steps = []
    for npc_id, option, candidate, d_meta in arbitrated:
        actor = developed_actor(world, state, npc_id)
        post_appraisals[npc_id] = reduce_post_cognition_appraisal(
            actor, state, candidate, state.get("genre")
        )
        steps.append(_build_reply_step(
            world, state, npc_id, option, candidate, d_meta,
            f"s{state['turn']}.{len(steps) + 1}", memory_ranker=memory_ranker,
        ))
    if post_appraisals:
        turn_knowledge["post_appraisals"] = post_appraisals
    update_goals(world, state)
    apply_entities(state, additions)
    transcript = deepcopy(turn["transcript"])
    commit_events = deepcopy(turn.get("commit_events") or [])
    for entity_id, entity in additions.items():
        transcript.append({
            "role": "system", "speaker_id": "system", "speaker": "Hệ thống",
            "text": f"Bạn tìm thấy {entity['name']}.",
        })
        commit_events.append({
            "id": f"entity:{entity['request_id']}", "turn": state["turn"],
            "world_clock": state["clock_seconds"], "actor_id": user,
            "kind": "entity_created", "location": entity["parent"],
            "payload": {"entity_id": entity_id, "caused_by": entity["request_id"]},
            "witnesses": [user],
        })
    if len(additions) < len(turn.get("entity_requests") or []):
        transcript.append({
            "role": "system", "speaker_id": "system", "speaker": "Hệ thống",
            "text": "Bạn chưa xác nhận được thực thể đang tìm.",
        })
    return state, {
        "steps": steps,
        "reply_perception_version": 1,
        "transcript": transcript,
        "trace": decision_trace,
        "user_entries": deepcopy(turn.get("user_entries", [])),
        "memory_ids": deepcopy(turn.get("memory_ids") or {}),
        "commit_events": commit_events,
        "decision_meta": decision_meta,
        "knowledge": turn_knowledge,
        "acc_cognition": deepcopy(turn.get("acc_cognition") or {}),
        **({"queue_candidates": selected} if defer_dialogue else {}),
    }
