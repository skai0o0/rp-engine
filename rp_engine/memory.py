"""ACL-filtered Hybrid Memory RAG: SQLite FTS5 + sqlite-vec KNN + RRF + Lifecycle (0 LLM calls)."""

from __future__ import annotations

import hashlib
import math
import os
import re
import sqlite3
import struct
import zlib
from collections.abc import Callable
from contextlib import closing
from functools import cache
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
_LOCAL_DIM = 256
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

MEMORY_HALF_LIVES_SECONDS: dict[str, float | None] = {
    "dialogue_detail": 3 * 86400.0,
    "daily_event": 7 * 86400.0,
    "emotional": 30 * 86400.0,
    "important": 90 * 86400.0,
    "personal_knowledge": 180 * 86400.0,
    "core_identity": None,
    "world_truth": None,
    "active_commitment": None,
}

_GOOGLE_EMBED_CACHE: dict[str, list[float]] = {}
_ONNX_EMBED_CACHE: dict[str, list[float]] = {}
_DEFAULT_ONNX_MODEL = "intfloat/multilingual-e5-small"
_LOCAL_VECTOR_MODEL = "rp-local-hash-v1"
_GOOGLE_VECTOR_MODEL = "gemini-embedding-001"
MemoryRanker = Callable[[str, list[dict], str], tuple[dict[str, float], dict[str, float]]]


def _embedding_mode() -> str:
    return os.environ.get("RP_EMBEDDING_MODE", "onnx").strip().lower() or "onnx"


def _onnx_model() -> str:
    return os.environ.get("RP_ONNX_EMBEDDING_MODEL", _DEFAULT_ONNX_MODEL).strip()


def _embedding_model(mode: str) -> str:
    return {"onnx": _onnx_model(), "google": _GOOGLE_VECTOR_MODEL, "local": _LOCAL_VECTOR_MODEL}[
        mode
    ]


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


def _dense_vector_local(text: str) -> list[float]:
    sparse = _semantic_vector(text)
    if not sparse:
        return []
    dense = [0.0] * _LOCAL_DIM
    for idx, val in sparse.items():
        if 0 <= idx < _LOCAL_DIM:
            dense[idx] = float(val)
    return dense


def _cosine_sparse(a: dict[int, float], b: dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(val * b[idx] for idx, val in a.items() if idx in b)


def _google_embedding(text: str) -> list[float] | None:
    """Opt-in cached Google text embedding lookup (only when RP_EMBEDDING_MODE=google)."""
    if _embedding_mode() != "google":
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
            res = client.models.embed_content(model=_GOOGLE_VECTOR_MODEL, contents=text)
            vals = [float(v) for v in res.embeddings[0].values]
            if vals:
                _GOOGLE_EMBED_CACHE[digest] = vals
                return vals
    except Exception:  # noqa: BLE001 - safe fallback to local vector
        return None
    return None


@cache
def _get_onnx_embedder(model_name: str):
    try:
        from fastembed import TextEmbedding
        from fastembed.common.model_description import ModelSource, PoolingType

        if model_name == _DEFAULT_ONNX_MODEL and not any(
            row["model"].casefold() == model_name.casefold()
            for row in TextEmbedding.list_supported_models()
        ):
            # FastEmbed's built-in E5 entry is the 1024-dimensional large model.
            TextEmbedding.add_custom_model(
                model=model_name,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf="Xenova/multilingual-e5-small"),
                dim=384,
                model_file="onnx/model_quantized.onnx",
                output_name="last_hidden_state",
            )
        return TextEmbedding(model_name=model_name, local_files_only=True)
    except Exception:  # noqa: BLE001 - missing optional SDK, model cache or ONNX runtime
        return None


def _onnx_embedding(text: str, *, is_query: bool = False) -> list[float] | None:
    """Run a cached ONNX model with a separate E5 prefix for query and passage."""
    if _embedding_mode() != "onnx":
        return None
    model_name = _onnx_model()
    prefixed = f"{'query' if is_query else 'passage'}: {text.strip()}"
    digest = hashlib.sha256(f"{model_name}:{prefixed}".encode()).hexdigest()
    if digest in _ONNX_EMBED_CACHE:
        return _ONNX_EMBED_CACHE[digest]
    try:
        embedder = _get_onnx_embedder(model_name)
        if embedder is None:
            return None
        vals = [float(x) for x in next(iter(embedder.embed([prefixed])))]
        if (
            vals
            and all(math.isfinite(item) for item in vals)
            and (model_name != _DEFAULT_ONNX_MODEL or len(vals) == 384)
        ):
            _ONNX_EMBED_CACHE[digest] = vals
            return vals
    except Exception:  # noqa: BLE001 - safe offline fallback
        return None
    return None


def _dense_embedding(text: str, *, is_query: bool = False) -> tuple[list[float], str]:
    mode = _embedding_mode()
    if mode == "onnx" and (vec := _onnx_embedding(text, is_query=is_query)) is not None:
        return vec, "onnx"
    if mode == "google" and (vec := _google_embedding(text)) is not None:
        return vec, "google"
    return _dense_vector_local(text), "local"


def _sqlite_vec_available() -> bool:
    try:
        import sqlite_vec

        with closing(sqlite3.connect(":memory:")) as conn:
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            conn.execute("select vec_version()").fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


def embedding_status() -> dict[str, object]:
    """Describe the requested profile and locally detectable fallback."""
    mode = _embedding_mode()
    onnx_installed = False
    try:
        import fastembed  # noqa: F401

        onnx_installed = True
    except (ImportError, OSError):
        onnx_installed = False
    fallback = None
    effective_mode = mode
    if mode == "onnx" and (not onnx_installed or _get_onnx_embedder(_onnx_model()) is None):
        effective_mode = "local"
        fallback = "onnx_model_unavailable" if onnx_installed else "onnx_dependency_unavailable"
    elif mode == "google" and not os.environ.get("GOOGLE_AI_STUDIO_API_KEY", "").strip():
        effective_mode = "local"
        fallback = "google_key_unavailable"
    elif mode not in {"onnx", "google", "local"}:
        effective_mode = "local"
        fallback = "unknown_embedding_mode"
    return {
        "mode": mode,
        "onnx_model": _onnx_model(),
        "onnx_installed": onnx_installed,
        "requested_model": _embedding_model(mode) if mode in {"onnx", "google", "local"} else None,
        "requested_dimensions": (
            384
            if mode == "onnx" and _onnx_model() == _DEFAULT_ONNX_MODEL
            else _LOCAL_DIM
            if mode == "local"
            else None
        ),
        "effective_mode": effective_mode,
        "effective_model": _embedding_model(effective_mode),
        "effective_dimensions": (
            _LOCAL_DIM
            if effective_mode == "local"
            else 384
            if effective_mode == "onnx" and _onnx_model() == _DEFAULT_ONNX_MODEL
            else None
        ),
        "fallback_reason": fallback,
        "sqlite_vec_enabled": _sqlite_vec_available(),
    }


def _cosine_dense(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def _sqlite_vec_knn(
    query_vec: list[float], doc_vecs: list[tuple[str, list[float]]]
) -> dict[str, float] | None:
    if not query_vec or not doc_vecs:
        return {}
    dim = len(query_vec)
    valid = [(mid, vec) for mid, vec in doc_vecs if len(vec) == dim and any(vec)]
    if not valid or not any(query_vec):
        return {}
    try:
        import sqlite_vec

        with closing(sqlite3.connect(":memory:")) as conn:
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            conn.execute(
                f"CREATE VIRTUAL TABLE mem_vec USING vec0("
                f"mem_id TEXT PRIMARY KEY, embedding float[{dim}] distance_metric=cosine)"
            )
            pack_fmt = f"<{dim}f"
            conn.executemany(
                "INSERT INTO mem_vec(mem_id, embedding) VALUES (?, ?)",
                [(mid, struct.pack(pack_fmt, *vec)) for mid, vec in valid],
            )
            q_blob = struct.pack(pack_fmt, *query_vec)
            rows = conn.execute(
                "SELECT mem_id, distance FROM mem_vec WHERE embedding MATCH ? AND k = ? ORDER BY distance",
                (q_blob, len(valid)),
            ).fetchall()
        out: dict[str, float] = {}
        for mid, dist in rows:
            if dist is None or not math.isfinite(float(dist)):
                continue
            sim = max(0.0, 1.0 - float(dist))
            if sim > 0.05:
                out[str(mid)] = sim
        return out
    except Exception:  # noqa: BLE001 - safe fallback to pure Python cosine
        return None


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
    """Normalize V0.1/V0.2/V0.3/V1 episodic memory & summary records."""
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
    default_type = "important" if fact_id else "dialogue_detail"
    return {
        "id": mem_id,
        "content": content,
        "witnesses": list(raw.get("witnesses") or []),
        "retrieval_questions": questions,
        "memory_type": str(raw.get("memory_type") or default_type),
        "turn": int(raw.get("turn", 0)),
        "clock": raw.get("clock", ""),
        "location": raw.get("location", ""),
        "importance": float(raw.get("importance", 0.7 if fact_id else 0.5)),
        "emotional_intensity": float(raw.get("emotional_intensity", 0.6 if fact_id else 0.35)),
        "recall_strength": float(raw.get("recall_strength", 1.0)),
        "recall_count": int(raw.get("recall_count", 0)),
    }


def _snapshot_memories(world: dict, state: dict, npc_id: str) -> list[dict]:
    def is_witness(record: object) -> bool:
        return (
            isinstance(record, dict)
            and isinstance(record.get("witnesses"), (list, tuple))
            and npc_id in record["witnesses"]
        )

    memories = state.get("memories") or {}
    eligible = [
        normalize_memory(mem_id, raw, world) for mem_id, raw in memories.items() if is_witness(raw)
    ]
    for summary in state.get("memory_summaries") or []:
        if is_witness(summary):
            eligible.append(normalize_memory(summary["id"], summary, world))

    return eligible


def _ephemeral_ranking(eligible: list[dict], query_text: str) -> tuple[dict, dict]:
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

    # Channel 2: Vector KNN via sqlite-vec on ACL-eligible pool
    semantic_scores: dict[str, float] = {}
    cleaned_query = query_text.strip()
    if cleaned_query:
        q_dense, backend_mode = _dense_embedding(cleaned_query, is_query=True)
        doc_vecs: list[tuple[str, list[float]]] = []
        for mem in eligible:
            doc_text = " | ".join([mem["content"], *mem["retrieval_questions"]])
            if backend_mode == "onnx":
                d_vec = _onnx_embedding(doc_text, is_query=False)
            elif backend_mode == "google":
                d_vec = _google_embedding(doc_text)
            else:
                d_vec = _dense_vector_local(doc_text)
            if d_vec:
                doc_vecs.append((mem["id"], d_vec))
        vec_scores = _sqlite_vec_knn(q_dense, doc_vecs) if q_dense else {}
        if vec_scores is not None:
            semantic_scores = vec_scores
        else:
            for mid, d_vec in doc_vecs:
                sim = _cosine_dense(q_dense, d_vec)
                if sim > 0.05:
                    semantic_scores[mid] = sim

    return lexical_scores, semantic_scores


def retrieve_memories(
    world: dict,
    state: dict,
    npc_id: str,
    query_text: str,
    *,
    limit: int = 5,
    recent_limit: int = 2,
    ranker: MemoryRanker | None = None,
) -> list[dict]:
    """Filter witnesses first, then fuse the authorized lexical and vector rankings."""
    eligible = _snapshot_memories(world, state, npc_id)
    if not eligible or limit <= 0:
        return []
    by_id = {mem["id"]: mem for mem in eligible}
    current_turn = max(1, int(state.get("turn", 1)))
    lexical_scores, semantic_scores = {}, {}
    if query_text.strip():
        lexical_scores, semantic_scores = (
            ranker(npc_id, eligible, query_text)
            if ranker is not None
            else _ephemeral_ranking(eligible, query_text)
        )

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
                "memory_type": "daily_event" if kind == "emote" else "dialogue_detail",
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
        mtype = (
            "important"
            if step.get("facts")
            else ("emotional" if step.get("forbidden_outcomes") else "dialogue_detail")
        )
        memories.setdefault(
            mem_id,
            {
                "content": f"{speaker_name}: {text}",
                "witnesses": witnesses,
                "retrieval_questions": _dialogue_questions(speaker_name, text),
                "memory_type": mtype,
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


def reinforce_memories(state: dict, memory_ids: list[str]) -> int:
    """Reinforce recalled episodic memories ONLY on committed turns (§28)."""
    memories = state.get("memories") or {}
    count = 0
    for mem_id in dict.fromkeys(memory_ids):
        raw = memories.get(mem_id)
        if not isinstance(raw, dict):
            continue
        raw["recall_count"] = min(20, max(0, int(raw.get("recall_count", 0))) + 1)
        if "recall_strength" in raw:
            raw["recall_strength"] = round(min(1.0, float(raw["recall_strength"]) + 0.05), 4)
        count += 1
    return count


def apply_memory_decay(state: dict, elapsed_seconds: int) -> None:
    """Apply type-specific half-life decay with recall reinforcement (§28)."""
    if elapsed_seconds <= 0:
        return
    for raw in (state.get("memories") or {}).values():
        if not isinstance(raw, dict) or "recall_strength" not in raw or "fact_id" in raw:
            continue
        mtype = str(raw.get("memory_type") or "dialogue_detail")
        base_half_life = MEMORY_HALF_LIVES_SECONDS.get(mtype, 3 * 86400.0)
        if base_half_life is None:
            continue
        importance = float(raw.get("importance", 0.5))
        intensity = float(raw.get("emotional_intensity", 0.35))
        recall_count = min(20, max(0, int(raw.get("recall_count", 0))))
        half_life = (
            base_half_life
            * (1.0 + 3.0 * importance + 2.0 * intensity)
            * (1.0 + 0.15 * recall_count)
        )
        decayed = float(raw["recall_strength"]) * math.pow(2.0, -elapsed_seconds / half_life)
        raw["recall_strength"] = round(max(0.05, min(1.0, decayed)), 4)


fold_vi = _fold
semantic_vector = _semantic_vector
cosine_sparse = _cosine_sparse
