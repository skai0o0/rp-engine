"""ACL-filtered Hybrid Memory RAG: SQLite FTS5 + Semantic Cosine + RRF (0 generative LLM calls)."""

from __future__ import annotations

import hashlib
import math
import os
import re
import sqlite3
import zlib
from contextlib import closing
from unicodedata import category, normalize

_STOPWORDS = frozenset(
    {
        "tôi",
        "mình",
        "cậu",
        "bạn",
        "anh",
        "chị",
        "em",
        "tớ",
        "ta",
        "họ",
        "ấy",
        "này",
        "kia",
        "đó",
        "đây",
        "là",
        "thì",
        "mà",
        "của",
        "và",
        "hay",
        "hoặc",
        "với",
        "cho",
        "về",
        "trong",
        "ngoài",
        "trên",
        "dưới",
        "có",
        "không",
        "chưa",
        "đã",
        "đang",
        "sẽ",
        "rồi",
        "lại",
        "cũng",
        "vẫn",
        "rất",
        "quá",
        "lắm",
        "gì",
        "nào",
        "sao",
        "vậy",
        "thế",
        "nhé",
        "nhỉ",
        "nha",
        "ạ",
        "ơi",
        "đi",
        "đến",
        "tới",
        "lên",
        "xuống",
        "ra",
        "vào",
        "được",
        "bị",
        "phải",
        "nên",
        "vì",
        "nếu",
        "khi",
        "lúc",
        "nhưng",
        "như",
        "cứ",
        "để",
        "làm",
        "nói",
        "hỏi",
    }
)
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

# Deterministic semantic concept dimensions (240..247) for Vietnamese RP themes.
_CONCEPT_CLUSTERS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        240,
        (
            "gian",
            "tranh mat",
            "xa lanh",
            "lanh nhat",
            "bo qua",
            "buon",
            "that hua",
            "khong den",
            "tai sao",
            "sao vay",
        ),
    ),
    (241, ("sinh nhat", "loi hua", "hua", "hom qua", "du tiec", "that hua")),
    (242, ("benh vien", "nhap vien", "cap cuu", "me", "om", "khoe", "on roi")),
    (243, ("xin loi", "tha thu", "lam hoa", "thong cam", "thoi gian", "khong can")),
    (244, ("dong cua", "dep tiem", "sang quan", "tin don", "nghe don", "hop dong", "thue quan")),
    (245, ("nau", "mon", "com", "bep", "ca phe", "pha che", "thom")),
    (246, ("moi", "vao day", "gap", "cung")),
    (247, ("khoa", "chia khoa", "cua", "mo khoa", "kho")),
)

_GOOGLE_EMBED_CACHE: dict[str, list[float]] = {}


def _fold(text: str) -> str:
    decomposed = normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    stripped = "".join(ch for ch in decomposed if category(ch) != "Mn")
    return " ".join(stripped.casefold().split())


def _fts_tokens(query_text: str) -> list[str]:
    folded = normalize("NFC", query_text).casefold()
    seen: list[str] = []
    for token in _WORD_RE.findall(folded):
        if len(token) < 2 or token in _STOPWORDS or token in seen:
            continue
        seen.append(token)
        if len(seen) >= 12:
            break
    return seen


def _semantic_vector(text: str) -> dict[int, float]:
    """Build a deterministic 256-dim L2-normalized sparse vector for Vietnamese text."""
    folded = _fold(text)
    if not folded:
        return {}
    vec: dict[int, float] = {}
    padded = f" {folded} "
    for idx, phrases in _CONCEPT_CLUSTERS:
        hits = sum(1 for phrase in phrases if phrase in padded)
        if hits:
            vec[idx] = 2.5 * hits

    compact = folded.replace(" ", "_")
    for n in (3, 4):
        if len(compact) >= n:
            for i in range(len(compact) - n + 1):
                gram = compact[i : i + n]
                bucket = zlib.crc32(gram.encode("utf-8")) % 240
                vec[bucket] = vec.get(bucket, 0.0) + 1.0

    norm = math.sqrt(sum(v * v for v in vec.values()))
    if norm <= 0.0:
        return {}
    return {k: v / norm for k, v in vec.items()}


def _cosine_sparse(a: dict[int, float], b: dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(val * b[idx] for idx, val in a.items() if idx in b)


def _google_embedding(text: str) -> list[float] | None:
    """Opt-in cached Google text embedding lookup (only when RP_EMBEDDING_MODE=google)."""
    if os.environ.get("RP_EMBEDDING_MODE", "local").strip().lower() != "google":
        return None
    key = os.environ.get("GOOGLE_AI_STUDIO_API_KEY", "").strip()
    if not key:
        return None
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest in _GOOGLE_EMBED_CACHE:
        return _GOOGLE_EMBED_CACHE[digest]
    try:
        from google import genai

        with genai.Client(enterprise=False, api_key=key) as client:
            res = client.models.embed_content(model="gemini-embedding-001", contents=text)
            vals = list(res.embeddings[0].values)
            if vals:
                _GOOGLE_EMBED_CACHE[digest] = vals
                return vals
    except Exception:  # noqa: BLE001 - safe fallback to deterministic local semantic vector
        return None
    return None


def _cosine_dense(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def _clock_str(clock_seconds: int) -> str:
    seconds = clock_seconds % 86400
    return f"{seconds // 3600:02}:{seconds % 3600 // 60:02}:{seconds % 60:02}"


def _dedupe(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def normalize_memory(mem_id: str, raw: dict, world: dict) -> dict:
    """Normalize V0.1/V0.2/V0.3 episodic memory & summary records."""
    fact_id = raw.get("fact_id")
    content = raw.get("content")
    if not content and fact_id and fact_id in world.get("fact_catalog", {}):
        content = world["fact_catalog"][fact_id]["text"]
    if not content:
        content = raw.get("text") or f"Sự kiện {mem_id}"
    questions = list(raw.get("retrieval_questions") or [])
    if not questions and fact_id == "birthday_missed":
        questions = [
            "Tại sao Bella giận?",
            "Hôm qua có chuyện gì ở sinh nhật Bella?",
            "Người chơi từng hứa gì với Bella?",
        ]
    return {
        "id": mem_id,
        "content": content,
        "witnesses": list(raw.get("witnesses") or []),
        "retrieval_questions": questions,
        "turn": int(raw.get("turn", 0)),
        "clock": raw.get("clock", ""),
        "location": raw.get("location", ""),
        "importance": float(raw.get("importance", 0.7 if fact_id else 0.5)),
        "emotional_intensity": float(raw.get("emotional_intensity", 0.6 if fact_id else 0.35)),
        "recall_strength": float(raw.get("recall_strength", 1.0)),
        "recall_count": int(raw.get("recall_count", 0)),
    }


def retrieve_memories(
    world: dict,
    state: dict,
    npc_id: str,
    query_text: str,
    *,
    limit: int = 5,
    recent_limit: int = 2,
) -> list[dict]:
    """Pre-filter memories + summaries by Knowledge ACL (`witnesses`), then fuse FTS5 + Semantic via RRF."""
    memories = state.get("memories") or {}
    eligible = [
        normalize_memory(mem_id, raw, world)
        for mem_id, raw in memories.items()
        if npc_id in raw.get("witnesses", [])
    ]
    for summary in state.get("memory_summaries") or []:
        if npc_id in summary.get("witnesses", []):
            eligible.append(normalize_memory(summary["id"], summary, world))

    if not eligible:
        return []

    by_id = {mem["id"]: mem for mem in eligible}
    current_turn = max(1, int(state.get("turn", 1)))
    tokens = _fts_tokens(query_text)
    lexical_scores: dict[str, float] = {}

    if tokens:
        fts_query = " OR ".join(f'"{token}"' for token in tokens)
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.execute(
                """CREATE VIRTUAL TABLE mem_fts USING fts5(
                    id UNINDEXED,
                    content,
                    retrieval_questions,
                    tokenize = 'unicode61 remove_diacritics 0'
                )"""
            )
            conn.executemany(
                "INSERT INTO mem_fts (id, content, retrieval_questions) VALUES (?, ?, ?)",
                [
                    (mem["id"], mem["content"], " | ".join(mem["retrieval_questions"]))
                    for mem in eligible
                ],
            )
            try:
                rows = conn.execute(
                    "SELECT id, bm25(mem_fts, 0.0, 1.0, 0.7) AS rank FROM mem_fts WHERE mem_fts MATCH ?",
                    (fts_query,),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        for mem_id, rank in rows:
            raw_bm25 = abs(float(rank))
            lexical_scores[mem_id] = raw_bm25 / (1.0 + raw_bm25)

    # Channel 2: Semantic cosine similarity on ACL-eligible pool
    semantic_scores: dict[str, float] = {}
    cleaned_query = query_text.strip()
    if cleaned_query:
        dense_q = _google_embedding(cleaned_query)
        q_vec = _semantic_vector(cleaned_query)
        for mem in eligible:
            doc_text = " | ".join([mem["content"], *mem["retrieval_questions"]])
            if dense_q is not None and (dense_d := _google_embedding(doc_text)) is not None:
                sim = _cosine_dense(dense_q, dense_d)
            else:
                sim = _cosine_sparse(q_vec, _semantic_vector(doc_text))
            if sim > 0.05:
                semantic_scores[mem["id"]] = sim

    # Reciprocal Rank Fusion (RRF, k=60)
    rrf_scores: dict[str, float] = {}
    lex_ranked = sorted(lexical_scores, key=lambda mid: (-lexical_scores[mid], mid))
    sem_ranked = sorted(semantic_scores, key=lambda mid: (-semantic_scores[mid], mid))
    for rank_idx, mid in enumerate(lex_ranked, 1):
        rrf_scores[mid] = rrf_scores.get(mid, 0.0) + 1.0 / (60.0 + rank_idx)
    for rank_idx, mid in enumerate(sem_ranked, 1):
        rrf_scores[mid] = rrf_scores.get(mid, 0.0) + 1.0 / (60.0 + rank_idx)
    max_rrf = 2.0 / 61.0

    def score_of(mem: dict) -> float:
        recency = max(0.0, 1.0 - min(current_turn - mem["turn"], 20) / 20.0)
        if mem["id"] in rrf_scores:
            rrf_norm = min(1.0, rrf_scores[mem["id"]] / max_rrf)
            return (
                0.55 * rrf_norm
                + 0.15 * mem["importance"]
                + 0.10 * mem["emotional_intensity"]
                + 0.10 * recency
                + 0.10 * mem["recall_strength"]
            )
        return (
            0.30 * mem["importance"]
            + 0.25 * mem["emotional_intensity"]
            + 0.25 * recency
            + 0.20 * mem["recall_strength"]
        )

    ranked_ids = sorted(
        rrf_scores,
        key=lambda mid: (-score_of(by_id[mid]), -by_id[mid]["turn"], mid),
    )
    recent_ids = [
        mem["id"]
        for mem in sorted(
            [m for m in eligible if m["turn"] > 0 and not str(m["id"]).startswith("mem_sum_")],
            key=lambda m: (-m["turn"], m["id"]),
        )[:recent_limit]
    ]

    chosen_ids: list[str] = []
    for mem_id in [*ranked_ids, *recent_ids]:
        if mem_id not in chosen_ids:
            chosen_ids.append(mem_id)
        if len(chosen_ids) >= limit:
            break

    # Backfill remaining slots with highest-scoring ACL-eligible memories.
    if len(chosen_ids) < limit:
        rest = sorted(
            (mem for mem in eligible if mem["id"] not in chosen_ids),
            key=lambda mem: (-score_of(mem), mem["id"]),
        )
        for mem in rest[: limit - len(chosen_ids)]:
            chosen_ids.append(mem["id"])

    return [
        {
            "id": mem_id,
            "turn": by_id[mem_id]["turn"],
            "content": by_id[mem_id]["content"],
            "score": round(score_of(by_id[mem_id]), 4),
        }
        for mem_id in chosen_ids
    ]


def recent_witnessed_dialogue(state: dict, npc_id: str, *, limit: int = 4) -> list[dict]:
    """Return recent room events strictly witnessed by `npc_id`."""
    entries = [
        {
            "turn": item["turn"],
            "speaker": item["speaker"],
            "kind": item["kind"],
            "text": item["text"],
        }
        for item in state.get("recent_log") or []
        if npc_id in item.get("witnesses", [])
    ]
    return entries[-limit:]


def _dialogue_questions(speaker_name: str, text: str) -> list[str]:
    snippet = text if len(text) <= 80 else f"{text[:79]}…"
    return [f"{speaker_name} đã nói hoặc làm gì: {snippet}"]


def record_turn_memories(
    world: dict,
    state: dict,
    *,
    user_entries: list[dict],
    npc_steps: list[dict],
    npc_texts: dict[str, str],
) -> None:
    """Persist witnessed episodic memories and recent room log at commit time."""
    turn = int(state.get("turn", 0))
    clock = _clock_str(int(state.get("clock_seconds", 0)))
    user_id = world["player"]["id"]
    user_name = world["player"]["name"]
    memories = state.setdefault("memories", {})
    recent_log = state.setdefault("recent_log", [])

    for index, entry in enumerate(user_entries, 1):
        witnesses = _dedupe([user_id, *entry.get("witnesses", [])])
        kind = entry["kind"]
        text = entry["text"]
        prefix = user_name if kind == "say" else f"{user_name} (cử chỉ)"
        mem_id = f"mem_t{turn}_u{index}"
        memories.setdefault(
            mem_id,
            {
                "content": f"{prefix}: {text}",
                "witnesses": witnesses,
                "retrieval_questions": _dialogue_questions(user_name, text),
                "turn": turn,
                "clock": clock,
                "location": entry.get("location", state["positions"][user_id]),
                "importance": 0.6 if kind == "say" else 0.45,
                "emotional_intensity": 0.45 if kind == "say" else 0.35,
                "recall_strength": 1.0,
                "recall_count": 0,
            },
        )
        recent_log.append(
            {
                "turn": turn,
                "speaker_id": user_id,
                "speaker": user_name,
                "kind": "action" if kind == "emote" else "user",
                "text": text,
                "witnesses": witnesses,
            }
        )

    for index, step in enumerate(npc_steps, 1):
        step_id = step["step_id"]
        text = npc_texts.get(step_id)
        if not text:
            continue
        speaker_id = step["speaker_id"]
        speaker_name = step["speaker"]
        witnesses = _dedupe([speaker_id, *step.get("audience_ids", [])])
        mem_id = f"mem_t{turn}_n{index}"
        memories.setdefault(
            mem_id,
            {
                "content": f"{speaker_name}: {text}",
                "witnesses": witnesses,
                "retrieval_questions": _dialogue_questions(speaker_name, text),
                "turn": turn,
                "clock": clock,
                "location": state["positions"].get(speaker_id, ""),
                "importance": 0.65 if step.get("facts") else 0.55,
                "emotional_intensity": 0.5 if step.get("forbidden_outcomes") else 0.35,
                "recall_strength": 1.0,
                "recall_count": 0,
            },
        )
        recent_log.append(
            {
                "turn": turn,
                "speaker_id": speaker_id,
                "speaker": speaker_name,
                "kind": "npc",
                "text": text,
                "witnesses": witnesses,
            }
        )

    if len(recent_log) > 24:
        del recent_log[:-24]


def apply_memory_decay(state: dict, elapsed_seconds: int) -> None:
    """Apply gentle half-life decay to episodic memories without deleting records."""
    if elapsed_seconds <= 0:
        return
    base_half_life = 3 * 86400.0
    for raw in (state.get("memories") or {}).values():
        if "recall_strength" not in raw or "fact_id" in raw:
            continue
        importance = float(raw.get("importance", 0.5))
        intensity = float(raw.get("emotional_intensity", 0.35))
        half_life = base_half_life * (1.0 + 3.0 * importance + 2.0 * intensity)
        decayed = float(raw["recall_strength"]) * math.pow(2.0, -elapsed_seconds / half_life)
        raw["recall_strength"] = round(max(0.05, min(1.0, decayed)), 4)


fold_vi = _fold
semantic_vector = _semantic_vector
cosine_sparse = _cosine_sparse
