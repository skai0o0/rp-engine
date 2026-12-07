"""One-off RP Lab pilot. Default checks readiness; --execute enables paid requests."""

import argparse
import asyncio
import http.client
import json
import math
import os
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.decision_pilot_cases import (
    CASES,
    DISTRACTORS,
    LANGUAGE_CASES,
    PARAPHRASES,
    PERMUTATIONS,
    payload,
)

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / ".runtime" / "decision-pilot"
LEDGER = HERE / "openrouter-native.jsonl"
HOST = "openrouter.ai"
ROUTE = "/api/alpha/decisions"
MODELS = {"jev": "typesafe/jev-1.14", "clef": "cloudflare/clef-flash"}
RATES = {"jev": Decimal("0.042"), "clef": Decimal("0.038")}
RESERVED_TOKENS = 2500
MAX_ATTEMPTS_PER_MODEL = 40
MAX_ATTEMPTS = 80
MAX_TOKENS = 200_000
MAX_COST = Decimal("0.02")


def now():
    return datetime.now(timezone.utc).isoformat()


def openrouter_key():
    from dotenv import dotenv_values

    return (os.environ.get("OPENROUTER_API_KEY")
            or dotenv_values(REPO / ".env").get("OPENROUTER_API_KEY") or "").strip()


def requests_for_cases():
    for case in CASES:
        yield case, "A"
    for variants, variant in (
        (PERMUTATIONS, "permutation"), (PARAPHRASES, "paraphrase"),
        (DISTRACTORS, "distractor"),
    ):
        for case in CASES:
            if case["id"] in variants:
                yield case, variant


def language_cases():
    for case in CASES:
        if case["id"] in LANGUAGE_CASES:
            for variant in ("B", "C"):
                yield case, variant


def wire_body(model, data):
    return json.dumps({
        **data, "model": MODELS[model], "provider": {"allow_fallbacks": False, "max_price": {
            "prompt": float(RATES[model]), "completion": 0, "request": 0,
        }},
    }, ensure_ascii=False, separators=(",", ":")).encode()


def check_body(model, data):
    body = wire_body(model, data)
    # Keep a deliberately short request with room for provider framing.
    if len(body) > RESERVED_TOKENS - 512 or not 1 <= len(data["questions"]) <= 3:
        raise ValueError("pilot_packet_exceeds_preflight_limits")
    return body


class StopCalls(RuntimeError):
    pass


class Journal:
    def __init__(self, token):
        self.token = token
        self.rows = self.read_rows()
        self.seen = set()
        for row in self.rows:
            if row["event"] == "dispatch":
                self.seen.add((row["model"], row["case"], row["variant"]))
            elif row.get("http_status") is None and row.get("error_type") == "PermissionError":
                self.seen.discard((row["model"], row["case"], row["variant"]))
        self.halted = set()
        self.consecutive_errors = Counter()

    @staticmethod
    def read_rows():
        if not LEDGER.exists():
            return []
        return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line]

    def append(self, row):
        with LEDGER.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps({"at": now(), **row}, ensure_ascii=False, allow_nan=False) + "\n")
            file.flush()
            os.fsync(file.fileno())
        self.rows.append(row)

    def reserve(self, model):
        attempts = Counter(row["model"] for row in self.rows if row["event"] == "dispatch")
        usage_exceeded = any(row.get("outcome") == "usage_budget_violation" for row in self.rows)
        total = sum(attempts.values())
        planned_cost = sum(RATES[m] * n * RESERVED_TOKENS / 1_000_000 for m, n in attempts.items())
        measured_cost = sum(Decimal(str(row["cost_usd"])) for row in self.rows
                            if row.get("cost_usd") is not None)
        if usage_exceeded or (
            attempts[model] >= MAX_ATTEMPTS_PER_MODEL
            or total >= MAX_ATTEMPTS
            or (total + 1) * RESERVED_TOKENS > MAX_TOKENS
            or max(planned_cost, measured_cost) + RATES[model] * RESERVED_TOKENS / 1_000_000 > MAX_COST
        ):
            raise StopCalls("pilot_budget_limit")

    def attempt(self, model, case_id, variant, data, *, chain=None, round_no=None):
        if model in self.halted or not self.token:
            raise StopCalls("provider_not_ready")
        key = (model, case_id, variant)
        if key in self.seen:
            raise StopCalls("attempt_already_recorded")
        body = check_body(model, data)
        self.reserve(model)
        ids = {"model": model, "case": case_id, "variant": variant}
        if chain is not None:
            ids.update(chain=chain, round=round_no)
        self.append({"event": "dispatch", **ids, "bytes": len(body), "batch_size": len(data["questions"]),
                     "tokens_reserved": RESERVED_TOKENS, "request_native": json.loads(body)})
        self.seen.add(key)
        conn = http.client.HTTPSConnection(HOST, timeout=12)
        began = perf_counter()
        native = None
        raw = None
        status = None
        error = None
        try:
            conn.request("POST", ROUTE, body, {"Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json; charset=utf-8", "Accept": "application/json"})
            received = conn.getresponse()
            status = received.status
            raw = received.read().decode("utf-8", errors="replace")
            if self.token in raw:
                raw = raw.replace(self.token, "[REDACTED]")
            try:
                native = json.loads(raw, parse_constant=reject_constant)
            except ValueError:
                error = "invalid_json_response"
        except (OSError, http.client.HTTPException) as exc:
            error = type(exc).__name__
        finally:
            latency = round((perf_counter() - began) * 1000, 3)
            conn.close()
        result = native if isinstance(native, dict) else None
        usage = result.get("usage") if result else None
        if usage is None and isinstance(native, dict):
            usage = native.get("usage")
        answers = result.get("answers") if result else None
        outcome = "ok" if (
            status and 200 <= status < 300 and isinstance(answers, dict)
            and set(answers) == set(data["questions"])
            and all(isinstance(answers[key], dict) and answers[key].get("type") == question["type"]
                    and extract_value(question, answers[key]) is not None
                    for key, question in data["questions"].items())
        ) else "provider_error"
        if outcome == "provider_error" and error is None:
            error = "http_error" if status and not 200 <= status < 300 else "native_answer_schema"
        if status is None and error == "PermissionError":
            outcome = "local_network_denied"
        if isinstance(usage, dict) and isinstance(usage.get("input_tokens"), int):
            if usage["input_tokens"] > RESERVED_TOKENS:
                outcome = "usage_budget_violation"
        cost = usage.get("cost") if isinstance(usage, dict) else None
        cost = cost if type(cost) in {int, float} and math.isfinite(cost) and cost >= 0 else None
        self.append({"event": "result", **ids, "http_status": status, "outcome": outcome,
                     "error_type": error, "latency_ms": latency, "usage_native": usage,
                     "cost_usd": cost, "response_native": native, "body_native": raw})
        if outcome == "ok":
            self.consecutive_errors[model] = 0
            return result
        self.consecutive_errors[model] += 1
        if status in {401, 402, 403}:
            self.halted.update(MODELS)
        if status in {404, 429} or self.consecutive_errors[model] >= 2:
            self.halted.add(model)
        raise StopCalls(outcome)


def reject_constant(value):
    raise ValueError("invalid_number", value)


def run_cases(journal, model, entries):
    for case, variant in entries:
        if model in journal.halted:
            return
        try:
            journal.attempt(model, case["id"], variant, payload(case, variant))
        except StopCalls as exc:
            if str(exc) in {"pilot_budget_limit", "provider_not_ready"}:
                return


def summarize():
    rows = Journal.read_rows()
    report = {}
    by_case = {case["id"]: case for case in CASES}
    for model in MODELS:
        counts = Counter()
        latencies = []
        reported_cost = Decimal(0)
        http_without_cost = 0
        native_tokens = Counter()
        scored = Counter()
        scored_by_group = {}
        recorded = {}
        distributions = {}
        for row in rows:
            if row.get("model") != model:
                continue
            if row.get("http_status") is None and row.get("error_type") == "PermissionError":
                counts["local_network_denied"] += 1
            else:
                counts[row.get("outcome") or row["event"]] += 1
            usage = row.get("usage_native") or {}
            if isinstance(usage, dict):
                for field in ("input_tokens", "output_tokens"):
                    if type(usage.get(field)) is int:
                        native_tokens[field] += usage[field]
            if row["event"] != "result":
                continue
            if row.get("http_status") is not None:
                if row.get("cost_usd") is None:
                    http_without_cost += 1
                else:
                    reported_cost += Decimal(str(row["cost_usd"]))
            if row["outcome"] != "ok":
                continue
            latencies.append(row["latency_ms"])
            case = by_case.get(row["case"])
            if not case:
                continue
            actual = row["response_native"]["answers"]
            values = {}
            for question in case["questions"]:
                answer = actual[question["id"]]
                answer_value = extract_value(question, answer)
                if answer_value is None:
                    continue
                kind = question["type"]
                values[question["id"]] = answer_value
                if isinstance(answer, dict) and isinstance(answer.get("probabilities"), dict):
                    distributions[case["id"], row["variant"], question["id"]] = answer["probabilities"]
                if row["variant"] == "A":
                    scored[kind + "_n"] += 1
                    if kind == "score":
                        scored["ordinal_absolute_error_sum"] += abs(answer_value - question["gold"])
                        hit = abs(answer_value - question["gold"]) < 0.5
                    elif kind == "noul":
                        hit = answer_value != 0.5 and (answer_value > 0.5) == question["gold"]
                    else:
                        hit = answer_value == question["gold"]
                    scored[kind + "_hits"] += hit
                    group_counts = scored_by_group.setdefault(case["group"], Counter())
                    group_counts["n"] += 1
                    group_counts["hits"] += hit
            recorded[case["id"], row["variant"]] = values
        pairs = []
        for (case_id, variant), values in recorded.items():
            baseline = "B" if variant == "C" else "A"
            if variant == "A" or (case_id, baseline) not in recorded:
                continue
            base = recorded[case_id, baseline]
            shifts = {}
            for key in base.keys() & values.keys():
                first = distributions.get((case_id, baseline, key))
                second = distributions.get((case_id, variant, key))
                if first and second and first.keys() == second.keys() and all(
                    type(p) in {int, float} and math.isfinite(p) for p in (*first.values(), *second.values())
                ):
                    shifts[key] = {"total_variation": 0.5 * sum(abs(first[k] - second[k]) for k in first)}
                elif isinstance(base[key], (int, float)) and isinstance(values[key], (int, float)):
                    shifts[key] = {"absolute_shift": abs(values[key] - base[key])}
            pairs.append({"case": case_id, "baseline": baseline, "variant": variant,
                          "baseline_values": base, "compared": values, "shifts": shifts})
        def a(case_id, question_id):
            return recorded.get((case_id, "A"), {}).get(question_id)

        directions = {}
        for name, hi, lo, question in (
            ("state", "state_pending", "state_complete", "act"),
            ("personality", "person_proactive", "person_reserved", "initiative"),
            ("implicature", "tone_late", "tone_early", "critical"),
            ("intent_now", "wants_acts_indirectly", "wants_defers", "intent_now"),
            ("desire_control", "wants_acts_indirectly", "wants_defers", "desire"),
        ):
            more, less = a(hi, question), a(lo, question)
            if more is not None and less is not None:
                directions[name] = more - less
        ordinal = [a(f"anger_{idx}", "anger") for idx in range(3)]
        latency_summary = None
        if latencies:
            lat = sorted(latencies)
            latency_summary = {"p50_ms": statistics.median(lat),
                               "p95_ms_nearest_rank": lat[(95 * len(lat) + 99) // 100 - 1],
                               "n": len(lat)}
        report[model] = {"counts": dict(counts), "native_usage_totals_reported": dict(native_tokens),
                         "reported_cost_usd": str(reported_cost),
                         "http_responses_without_cost": http_without_cost,
                         "scoring_A": dict(scored), "scoring_A_by_group": scored_by_group,
                         "signed_noul_shifts_A": directions, "ordinal_scores_A": ordinal,
                         "ordinal_strictly_increasing": (
                             ordinal[0] < ordinal[1] < ordinal[2] if None not in ordinal else None
                         ),
                         "matched_variants": pairs, "request_latency": latency_summary,
                         "queue_generations": [row for row in rows if row.get("model") == model
                                               and row["event"] == "queue_generation"]}
    return report


def extract_value(question, answer):
    kind = question["type"]
    value = answer.get(kind) if isinstance(answer, dict) else answer
    if kind == "choice":
        return value if isinstance(value, str) else None
    if type(value) in {int, float} and math.isfinite(value):
        return value
    return None


def run_queue(journal, model, *, recheck=False):
    """Run the engine's opt-in queue with a real provider and mock text stages."""
    sys.path.insert(0, str(REPO))
    try:
        from rp_engine.action_queue import ActionQueueConfig
        from rp_engine.contracts import TurnRequest
        from rp_engine.decision_provider import ChoiceAnswer, DecisionResponse, NoulAnswer, ScoreAnswer
        from rp_engine.service import MockBackend, TurnService
        from rp_engine.store import Store
        from rp_engine.world import initial_state
    except (ImportError, OSError) as exc:
        journal.append({"event": "queue_blocker", "model": model, "error_type": type(exc).__name__})
        return

    class NativeAdapter:
        def __init__(self, chain):
            self.chain = chain
            self.round = 0

        async def evaluate(self, request):
            self.round += 1
            if self.round > 3:
                raise StopCalls("chain_attempt_limit")
            questions = {}
            for item in request.questions:
                q = {"type": item.kind, "instructions": item.prompt}
                if item.kind == "choice":
                    q["criteria"] = {option.id: option.label for option in item.options}
                if item.kind == "score":
                    q["criteria"] = [level.label for level in item.levels]
                questions[item.question_id] = q
            response = journal.attempt(
                model, f"{self.chain}.{self.round}", "queue",
                {"state": request.state, "questions": questions},
                chain=self.chain, round_no=self.round,
            )
            answers = response["answers"]
            converted = {}
            for q in request.questions:
                value = answers[q.question_id]
                if q.kind == "noul":
                    converted[q.question_id] = NoulAnswer(
                        probability_yes=extract_value({"type": "noul"}, value),
                        confidence=value.get("confidence") if isinstance(value, dict) else None,
                    )
                elif q.kind == "choice":
                    converted[q.question_id] = ChoiceAnswer(
                        selected_id=value.get("choice"), probabilities=value["probabilities"],
                        confidence=value.get("confidence"),
                    )
                else:
                    distribution = value.get("probabilities")
                    if isinstance(distribution, dict):
                        if set(distribution) != {str(rank) for rank in range(len(q.levels))}:
                            raise ValueError("native_ordinal_support_mismatch")
                        distribution = {
                            level.id: distribution[str(rank)] for rank, level in enumerate(q.levels)
                        }
                    converted[q.question_id] = ScoreAnswer(
                        value=value.get("score"), probabilities=distribution,
                        confidence=value.get("confidence"),
                    )
            usage = response.get("usage") or {}
            return DecisionResponse(
                answers=converted,
                provider="openrouter",
                model_id=response.get("model") or MODELS[model],
                usage={
                    key: usage[key] for key in ("input_tokens", "output_tokens")
                    if type(usage.get(key)) is int and usage[key] >= 0
                },
            )

    def goal(key, text, kind, target, trigger=None, **fields):
        entry = {"id": key, "text": text, "status": "active",
                 "action": {"kind": kind, "target_id": target, **fields}}
        if trigger:
            entry["trigger"] = trigger
        return entry

    async def measure(case_id, blocked):
        if any(row.get("chain") == case_id and row["model"] == model for row in journal.rows
               if row["event"] == "dispatch"):
            return
        adapter = NativeAdapter(case_id)
        with TemporaryDirectory(prefix="decision-pilot-") as temp:
            store = Store(Path(temp) / "world.sqlite3")
            state = initial_state("golden")
            state["positions"]["bella"] = "living_room"
            state["item_locations"]["kitchen_key"] = "living_room"
            if blocked:
                state["actor_status"]["bella"] = "sleeping"
            state["goals"]["alice"] = [
                goal("open", "Mở cửa để chuẩn bị lớp", "open", "kitchen_door"),
                goal("speak", "Báo lại với Bella", "say", "bella",
                     {"kind": "take", "target_id": "kitchen_key"}),
            ]
            state["goals"]["bella"] = [
                goal("take", "Cất chìa khóa", "take", "kitchen_key",
                     {"kind": "open", "target_id": "kitchen_door"}),
            ]
            service = TurnService(store, MockBackend(), action_queue=ActionQueueConfig(
                max_micro_turns=3, max_decision_requests=3, decision_timeout_seconds=15,
            ), decision_provider=adapter)
            try:
                session = store.create_session("golden", state)
                start = perf_counter()
                generation = service.submit(session["id"], TurnRequest(
                    client_request_id="pilot", expected_state_version=0,
                    branch_id=session["branch_id"], segments=[{"kind": "look"}],
                ))
                await asyncio.gather(*service.tasks)
                elapsed = round((perf_counter() - start) * 1000, 3)
                saved = store.generation(session["id"], generation["id"])
                journal.append({"event": "queue_generation", "model": model, "case": case_id,
                    "status": saved["status"], "generation_latency_ms": elapsed,
                    "error": saved.get("error"), "generative_text": "mock",
                    "generative_text_dispatches": saved["api_calls"],
                    "decision_trace": (saved.get("metrics") or {}).get("decision_provider"),
                    "committed_events": store.list_events(session["id"], session["branch_id"])})
            finally:
                await service.close()

    async def series():
        suffix = "_recheck" if recheck else ""
        await measure("queue_open" + suffix, False)
        if model not in journal.halted:
            await measure("queue_listener_asleep" + suffix, True)

    asyncio.run(series())


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--summary", action="store_true")
    parser.add_argument("--queue-recheck", action="store_true")
    args = parser.parse_args()
    if args.summary:
        print(json.dumps(summarize(), indent=2))
        return
    token = openrouter_key()
    cases = list(requests_for_cases()) + list(language_cases())
    max_size = max(len(check_body(model, payload(c, v))) for model in MODELS for c, v in cases)
    assert len(CASES) == 12 and len(cases) + 6 <= MAX_ATTEMPTS_PER_MODEL
    print(json.dumps({"ready": bool(token), "endpoint": HOST + ROUTE,
                      "snapshot_count": len(CASES), "static_requests_per_model": len(cases),
                      "max_packet_bytes": max_size, "paid": bool(args.execute and token)}), flush=True)
    if not args.execute or not token:
        return
    HERE.mkdir(parents=True, exist_ok=True)
    lock = HERE / ".pilot.lock"
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        os.environ["RP_MODE"] = "mock"
        os.environ["RP_EMBEDDING_MODE"] = "local"
        os.environ["HF_HUB_OFFLINE"] = "1"
        journal = Journal(token)
        for model in MODELS:
            run_cases(journal, model, requests_for_cases())
            if model not in journal.halted:
                run_queue(journal, model, recheck=args.queue_recheck)
        for model in MODELS:
            run_cases(journal, model, language_cases())
        (HERE / "summary.json").write_text(
            json.dumps(summarize(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        lock.unlink()


if __name__ == "__main__":
    main()
