"""Hosted model adapters. Mock turns are handled locally by the service."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
from dataclasses import dataclass, field, replace
from functools import cache
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ValidationError

from .contracts import CognitiveProposal, ExpressionOutput

if TYPE_CHECKING:
    import httpx


@dataclass(frozen=True)
class ModelResult:
    payload: dict
    metrics: dict


class ProviderError(Exception):
    """Public failure code and optional allowlisted, non-content metrics."""

    def __init__(self, code: str, metrics: dict | None = None):
        super().__init__(code)
        self.code = code
        self.metrics = metrics


OutputMode = Literal["json", "tool"]


@dataclass(frozen=True)
class ModelProfile:
    provider: str
    model: str
    output_mode: OutputMode
    route: str | None = None
    reasoning: str = "auto"
    temperature: float | None = None
    prompt_version: str = "v1"


# Alternatives are selectable profiles, not an ordered runtime fallback chain.
COGNITION_MODELS = (
    "z-ai/glm-5.3-flash",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "deepseek/deepseek-v4.1-flash-1017",
)
COGNITION_REASONING = {
    "z-ai/glm-5.3-flash": {"low", "medium", "high"},
    "openai/gpt-oss-20b": {"low", "medium", "high"},
    "openai/gpt-oss-120b": {"low", "medium", "high"},
    "deepseek/deepseek-v4.1-flash-1017": {"off"},
}
EXPRESSION_MODELS = ("gemma-4-31b-it", "gemma-4-26b-a4b-it")
DECISION_MODELS = ("typesafe/jev-1.14", "cloudflare/clef-flash")
_PROVIDER_KEYS = {"openrouter": "OPENROUTER_API_KEY", "google_ai_studio": "GOOGLE_AI_STUDIO_API_KEY"}
_OPENROUTER_URL = "https://openrouter.ai/api/v1"
_GOOGLE_URL = "https://generativelanguage.googleapis.com"
_CORE_PROMPTS_DIR = Path(__file__).with_name("data") / "prompts" / "core"


def provider_key(provider: str) -> str:
    return os.environ.get(_PROVIDER_KEYS[provider], "").strip()


def expression_selection(model: str) -> str:
    # Older saves and clients use bare Gemma IDs.
    return model.removeprefix("google/")


def configured_decision_model() -> str:
    model = os.environ.get("RP_DECISION_MODEL", DECISION_MODELS[0]).strip()
    if model not in DECISION_MODELS:
        raise ProviderError("provider_config")
    return model


@cache
def _prompt(role: str, version: str) -> tuple[str, str]:
    name, _, digest = version.partition(":")
    if not re.fullmatch(r"v[1-9][0-9]*", name):
        raise ProviderError("prompt_version_unavailable")
    try:
        path = _CORE_PROMPTS_DIR / role / f"{name}.md"
        instruction = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise ProviderError("prompt_version_unavailable") from None
    actual = sha256(instruction.encode("utf-8")).hexdigest()
    if not instruction or (digest and digest != actual):
        raise ProviderError("prompt_version_unavailable")
    return f"{name}:{actual}", instruction


def resolve_prompt_versions(cognition: ModelProfile, expression: ModelProfile) -> dict[str, str]:
    return {
        "cognition": _prompt("cognition", cognition.prompt_version)[0],
        "expression": _prompt("expression", expression.prompt_version)[0],
    }


@dataclass(frozen=True)
class _Stage:
    contract: type[BaseModel]
    tool_name: str
    role: str
    max_output_tokens: int
    language: Literal["en", "vi"] = "en"

    def output_instruction(self, mode: OutputMode, version: str = "v1") -> str:
        if self.language == "vi":
            end = (
                "Chỉ trả về đúng một đối tượng JSON hợp lệ, không kèm giải thích hay bình luận."
                if mode == "json"
                else f"Chỉ gọi đúng một hàm {self.tool_name}; tham số của hàm là kết quả cuối cùng."
            )
        else:
            end = (
                "Return only the JSON object; do not include commentary or analysis."
                if mode == "json"
                else f"Return only one {self.tool_name} function call. Its arguments are the final output."
            )
        return f"{_prompt(self.role, version)[1]}\n{end}"


_COGNITION = _Stage(
    CognitiveProposal,
    "submit_cognitive_proposal",
    "cognition",
    4096,
)
_EXPRESSION = _Stage(
    ExpressionOutput,
    "emit_roleplay_turn",
    "expression",
    4096,
    language="vi",
)


def _wire_schema(contract: type[BaseModel]) -> dict:
    """Inline the contract's refs and use the shared structured-output subset.

    Pydantic validates full constraints after generation; provider endpoints do not all
    support Pydantic's pattern, length or other validation keywords.
    """
    schema = contract.model_json_schema()
    definitions = schema.get("$defs", {})

    def convert(node: dict) -> dict:
        if "$ref" in node:
            return convert(definitions[node["$ref"].removeprefix("#/$defs/")])
        result = {key: node[key] for key in ("type", "enum", "required") if key in node}
        if "properties" in node:
            result["properties"] = {
                key: convert(value) for key, value in node["properties"].items()
            }
            result["required"] = list(result["properties"].keys())
            result["additionalProperties"] = False
        if "items" in node:
            result["items"] = convert(node["items"])
        return result

    return convert(schema)


class _InvalidOutput(Exception):
    pass


_FENCED_JSON = re.compile(
    r"\s*(?:```(?:json)?\s*(?:\r?\n|\s)(?P<fenced>.*?)\s*```|(?P<trailing>\{.*\})\s*```)\s*",
    re.DOTALL | re.IGNORECASE,
)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _parse_output(value: object, contract: type[BaseModel]) -> dict:
    if isinstance(value, str):
        try:
            return contract.model_validate_json(value, strict=True).model_dump(
                mode="json", exclude_unset=True
            )
        except ValidationError as err:
            if any(error.get("type") == "json_invalid" for error in err.errors()):
                match = _FENCED_JSON.fullmatch(value)
                if match:
                    inner = match.group("fenced") or match.group("trailing")
                    return contract.model_validate_json(inner, strict=True).model_dump(
                        mode="json", exclude_unset=True
                    )
                stripped = value.strip()
                if stripped.startswith("{") and stripped.endswith("}"):
                    repaired = _TRAILING_COMMA_RE.sub(r"\1", stripped)
                    if repaired != stripped:
                        return contract.model_validate_json(repaired, strict=True).model_dump(
                            mode="json", exclude_unset=True
                        )
            raise
    if isinstance(value, dict):
        return contract.model_validate(value, strict=True).model_dump(
            mode="json", exclude_unset=True
        )
    raise _InvalidOutput


def _token_counts(values: dict) -> dict:
    return {k: v for k, v in values.items() if type(v) is int and v >= 0}


def _cost(value: object) -> int | float | None:
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and math.isfinite(value) and value >= 0:
        return value
    return None


def _status_code(status: int | None) -> str:
    if status in (401, 403):
        return "provider_auth"
    if status in (408, 504):
        return "provider_timeout"
    if status == 429:
        return "provider_rate_limited"
    return "provider_unavailable"


@dataclass(frozen=True)
class HostedProvider:
    cognition: ModelProfile
    expression: ModelProfile
    timeout: float
    _openrouter_key: str = field(repr=False)
    _google_key: str = field(repr=False)
    _openrouter_transport: httpx.AsyncBaseTransport | None = field(repr=False)
    _google_transport: httpx.AsyncBaseTransport | None = field(repr=False)
    decision_model: str = DECISION_MODELS[0]
    _decision_transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    @property
    def decision_provider(self):
        from .openrouter_decisions import OpenRouterDecisionProvider

        return OpenRouterDecisionProvider(
            model=self.decision_model,
            api_key=self._openrouter_key,
            timeout=self.timeout,
            transport=self._decision_transport,
        )

    def pin_prompts(self, saved: dict[str, str] | None) -> tuple[HostedProvider, dict[str, str]]:
        cognition = self.cognition
        expression = self.expression
        if saved:
            cognition = replace(cognition, prompt_version=saved["cognition"])
            expression = replace(expression, prompt_version=saved["expression"])
        versions = resolve_prompt_versions(cognition, expression)
        return (
            replace(
                self,
                cognition=replace(cognition, prompt_version=versions["cognition"]),
                expression=replace(expression, prompt_version=versions["expression"]),
            ),
            versions,
        )

    async def cognize(self, context: dict) -> ModelResult:
        return await self._run(self.cognition, _COGNITION, context)

    async def express(self, context: dict) -> ModelResult:
        return await self._run(self.expression, _EXPRESSION, context)

    async def _run(self, profile: ModelProfile, stage: _Stage, context: dict) -> ModelResult:
        started = monotonic()
        metrics = {
            "provider": profile.provider,
            "model": profile.model,
            "mode": "live",
            "output_mode": profile.output_mode,
            "prompt_version": _prompt(stage.role, profile.prompt_version)[0],
            "cost": None,
        }
        if profile.route:
            metrics["route"] = profile.route
        try:
            text = json.dumps(context, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError, RecursionError):
            text = None
        if text is None:
            raise ProviderError("provider_invalid_input", metrics)

        try:
            async with asyncio.timeout(self.timeout):
                if profile.provider == "openrouter":
                    raw = await self._openrouter(profile, stage, text, metrics)
                else:
                    raw = await self._google(
                        profile, stage, text, metrics, context.get("steps", [])
                    )
                payload = _parse_output(raw, stage.contract)
        except TimeoutError:
            code = "provider_timeout"
        except (ValidationError, _InvalidOutput):
            code = "provider_invalid_output"
        except _CallError as error:
            code = error.code
        except ImportError:
            code = "provider_dependency_missing"
        except Exception as error:  # noqa: BLE001
            # SDK exceptions can embed credentials or raw provider content. Interactions
            # status errors expose status_code, unlike the other Google API surface.
            status = getattr(error, "status_code", None)
            code = _status_code(status if type(status) is int else None)
        else:
            return ModelResult(payload, metrics)
        finally:
            metrics["latency_ms"] = round((monotonic() - started) * 1000)

        # Raise outside the SDK exception handler so __context__ is not the raw exception.
        raise ProviderError(code, metrics)

    async def _openrouter(
        self, profile: ModelProfile, stage: _Stage, text: str, metrics: dict
    ) -> object:
        import httpx
        from openai import APIStatusError, APITimeoutError, AsyncOpenAI

        schema = _wire_schema(stage.contract)
        routing: dict = {"require_parameters": True, "allow_fallbacks": False}
        if profile.route:
            routing["only"] = [profile.route]
        extra_body: dict = {"provider": routing}
        model = f"google/{profile.model}" if stage is _EXPRESSION else profile.model
        metrics["model"] = model
        thinking_active = profile.reasoning not in ("auto", "off") or (
            profile.model.startswith("deepseek/") and profile.reasoning != "off"
        )
        if profile.reasoning == "off":
            extra_body["reasoning"] = {"enabled": False}
        elif profile.reasoning != "auto":
            extra_body["reasoning"] = {"effort": profile.reasoning, "exclude": True}
        options: dict = {}
        if profile.temperature is not None and not thinking_active:
            options["temperature"] = profile.temperature
        if profile.output_mode == "tool":
            options["tools"] = [
                {"type": "function", "function": {"name": stage.tool_name, "parameters": schema}}
            ]
            options["tool_choice"] = {"type": "function", "function": {"name": stage.tool_name}}
        else:
            options["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": stage.tool_name, "schema": schema, "strict": True},
            }

        async with (
            httpx.AsyncClient(
                transport=self._openrouter_transport, timeout=self.timeout, follow_redirects=False
            ) as transport_client,
            AsyncOpenAI(
                api_key=self._openrouter_key,
                base_url=_OPENROUTER_URL,
                http_client=transport_client,
                timeout=self.timeout,
                max_retries=0,
            ) as client,
        ):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "system",
                            "content": stage.output_instruction(
                                profile.output_mode, profile.prompt_version
                            ),
                        },
                        {"role": "user", "content": text},
                    ],
                    max_completion_tokens=stage.max_output_tokens,
                    extra_body=extra_body,
                    **options,
                )
            except APITimeoutError:
                raise _CallError("provider_timeout") from None
            except APIStatusError as error:
                raise _CallError(_status_code(error.status_code)) from None

        resolved_model = getattr(response, "model", None)
        if isinstance(resolved_model, str) and re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,150}", resolved_model):
            metrics["resolved_model"] = resolved_model
        usage = getattr(response, "usage", None)
        if usage is not None:
            details = getattr(usage, "completion_tokens_details", None)
            prompt_details = getattr(usage, "prompt_tokens_details", None)
            metrics.update(
                _token_counts(
                    {
                        "input_tokens": getattr(usage, "prompt_tokens", None),
                        "output_tokens": getattr(usage, "completion_tokens", None),
                        "total_tokens": getattr(usage, "total_tokens", None),
                        "reasoning_tokens": getattr(details, "reasoning_tokens", None),
                        "cached_input_tokens": getattr(prompt_details, "cached_tokens", None),
                    }
                )
            )
            metrics["cost"] = _cost(getattr(usage, "cost", None))
        choices = getattr(response, "choices", None)
        if not choices or len(choices) != 1:
            raise _InvalidOutput
        choice = choices[0]
        if choice.finish_reason in {"stop", "length", "tool_calls", "content_filter", "function_call"}:
            metrics["finish_reason"] = choice.finish_reason
        message = choice.message
        if getattr(message, "refusal", None):
            raise _InvalidOutput
        calls = message.tool_calls or []
        if profile.output_mode == "json":
            if choice.finish_reason != "stop" or calls:
                raise _InvalidOutput
            return message.content
        if choice.finish_reason != "tool_calls" or len(calls) != 1:
            raise _InvalidOutput
        call = calls[0]
        if call.type != "function" or call.function.name != stage.tool_name:
            raise _InvalidOutput
        return call.function.arguments

    async def _google(
        self, profile: ModelProfile, stage: _Stage, text: str, metrics: dict, steps: list
    ) -> object:
        import httpx
        from google import genai
        from google.genai import errors, types

        schema = _wire_schema(stage.contract)
        instruction = stage.output_instruction(profile.output_mode, profile.prompt_version)
        slots = {}
        if len(steps) > 1:
            slots = {f"line_{i}_{s['speaker_id']}": s for i, s in enumerate(steps, 1)}
            schema = {
                "type": "object",
                "properties": {
                    key: {"type": "string", "description": f"Lời thoại cho bước {s['step_id']}."}
                    for key, s in slots.items()
                },
                "required": list(slots),
                "additionalProperties": False,
            }
            instruction += (
                "\nVới cảnh nhiều bước, mỗi trường line_N của schema chứa riêng lời thoại "
                "cho bước thứ N của kế hoạch và nhân vật ghi trong tên trường. Điền đủ mọi trường."
            )
        generation: dict = {"max_output_tokens": stage.max_output_tokens}
        if profile.temperature is not None:
            generation["temperature"] = profile.temperature
        options: dict = {}
        if profile.output_mode == "tool":
            options["tools"] = [
                {
                    "type": "function",
                    "name": stage.tool_name,
                    "description": "Submit the final output.",
                    "parameters": schema,
                }
            ]
            generation["tool_choice"] = {
                "allowed_tools": {"mode": "any", "tools": [stage.tool_name]}
            }
        else:
            options["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": schema,
            }

        async with httpx.AsyncClient(
            transport=self._google_transport, timeout=self.timeout, follow_redirects=False
        ) as transport_client:
            http_options = types.HttpOptions(
                base_url=_GOOGLE_URL,
                api_version="v1beta",
                timeout=max(1, math.ceil(self.timeout * 1000)),  # The SDK expects milliseconds.
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_async_client=transport_client,
            )
            async with genai.Client(
                enterprise=False, api_key=self._google_key, http_options=http_options
            ).aio as client:
                try:
                    response = await client.interactions.create(
                        model=profile.model,
                        input=text,
                        system_instruction=instruction,
                        generation_config=generation,
                        store=False,
                        automatic_continuation=False,
                        **options,
                    )
                except httpx.TimeoutException:
                    raise _CallError("provider_timeout") from None
                except errors.APIError as error:
                    raise _CallError(_status_code(error.code)) from None

        usage = response.usage
        if usage is not None:
            metrics.update(
                _token_counts(
                    {
                        "input_tokens": usage.total_input_tokens,
                        "output_tokens": usage.total_output_tokens,
                        "total_tokens": usage.total_tokens,
                        "reasoning_tokens": usage.total_thought_tokens,
                        "cached_input_tokens": usage.total_cached_tokens,
                        "tool_use_tokens": usage.total_tool_use_tokens,
                    }
                )
            )
        # Reasoning steps/signatures and any prose alongside a terminal call are discarded.
        calls = [step for step in response.steps or [] if step.type == "function_call"]
        if profile.output_mode == "json":
            if response.status != "completed" or calls:
                raise _InvalidOutput
            output = response.output_text
        else:
            if response.status not in ("requires_action", "completed") or len(calls) != 1:
                raise _InvalidOutput
            if calls[0].name != stage.tool_name:
                raise _InvalidOutput
            output = calls[0].arguments
        if not slots:
            return output
        try:
            lines = json.loads(output) if isinstance(output, str) else output
        except ValueError as error:
            raise _InvalidOutput from error
        if not isinstance(lines, dict) or lines.keys() != slots.keys():
            raise _InvalidOutput
        return {
            "messages": [
                {"step_id": s["step_id"], "speaker_id": s["speaker_id"], "text": lines[key]}
                for key, s in slots.items()
            ]
        }


class _CallError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _output_mode(name: str) -> OutputMode:
    mode = os.environ.get(name, "json").strip().lower()
    if mode in ("json", "tool"):
        return mode
    raise ProviderError("provider_config")


def _optional_temperature(name: str) -> float | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except ValueError:
        raise ProviderError("provider_config") from None
    if not math.isfinite(val) or not 0.0 <= val <= 2.0:
        raise ProviderError("provider_config")
    return val


def configured_model_profiles() -> tuple[ModelProfile, ModelProfile]:
    """Read server defaults without contacting a provider or loading credentials."""
    cognition = os.environ.get("RP_COGNITION_MODEL", COGNITION_MODELS[0]).strip()
    expression = expression_selection(
        os.environ.get("RP_EXPRESSION_MODEL", EXPRESSION_MODELS[0]).strip()
    )
    expression_provider = os.environ.get("RP_EXPRESSION_PROVIDER", "openrouter").strip()
    route = os.environ.get("RP_COGNITION_ROUTE", "").strip() or None
    if (
        cognition not in COGNITION_MODELS
        or expression not in EXPRESSION_MODELS
        or expression_provider not in _PROVIDER_KEYS
    ):
        raise ProviderError("provider_config")
    if route is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,119}", route):
        raise ProviderError("provider_config")
    reasoning = os.environ.get("RP_COGNITION_REASONING", "auto").strip().lower()
    if reasoning != "auto" and reasoning not in COGNITION_REASONING[cognition]:
        raise ProviderError("provider_config")
    return (
        ModelProfile(
            "openrouter",
            cognition,
            _output_mode("RP_COGNITION_OUTPUT"),
            route,
            reasoning,
            _optional_temperature("RP_COGNITION_TEMPERATURE"),
            os.environ.get("RP_COGNITION_PROMPT_VERSION", "v1").strip(),
        ),
        ModelProfile(
            expression_provider,
            expression,
            _output_mode("RP_EXPRESSION_OUTPUT"),
            temperature=_optional_temperature("RP_EXPRESSION_TEMPERATURE"),
            prompt_version=os.environ.get("RP_EXPRESSION_PROMPT_VERSION", "v1").strip(),
        ),
    )


def active_model_profiles(
    defaults: tuple[ModelProfile, ModelProfile], selection: tuple[str, str, str | None] | None
) -> tuple[ModelProfile, ModelProfile]:
    if selection is None:
        return defaults
    cognition, expression = defaults
    cognition_id, expression_id = selection[:2]
    expression_id = expression_selection(expression_id)
    # A saved model may disappear from an allowlist after a software update.
    if cognition_id in COGNITION_MODELS:
        reasoning = (
            cognition.reasoning
            if cognition.reasoning in COGNITION_REASONING[cognition_id]
            else "auto"
        )
        cognition = replace(cognition, model=cognition_id, reasoning=reasoning)
    if expression_id in EXPRESSION_MODELS:
        expression = replace(expression, model=expression_id)
    return cognition, expression


def build_provider(
    mode: str | None = None,
    *,
    openrouter_transport: httpx.AsyncBaseTransport | None = None,
    google_transport: httpx.AsyncBaseTransport | None = None,
    decision_transport: httpx.AsyncBaseTransport | None = None,
) -> HostedProvider:
    """Build live profiles from backend configuration; this does not contact any API."""
    if mode not in (None, "live", "hosted"):
        raise ProviderError("provider_config")

    cognition_profile, expression_profile = configured_model_profiles()
    try:
        timeout = float(os.environ.get("RP_PROVIDER_TIMEOUT_SECONDS", "30"))
    except ValueError:
        timeout = 0
    if not math.isfinite(timeout) or not 0 < timeout <= 3600:
        raise ProviderError("provider_config")

    openrouter_key = provider_key("openrouter")
    google_key = (
        provider_key("google_ai_studio") if expression_profile.provider == "google_ai_studio" else ""
    )
    if not openrouter_key or (expression_profile.provider == "google_ai_studio" and not google_key):
        raise ProviderError("provider_missing_credentials")
    route = cognition_profile.route
    if route and (openrouter_key in route or (google_key and google_key in route)):
        raise ProviderError("provider_config")
    return HostedProvider(
        cognition_profile,
        expression_profile,
        timeout,
        openrouter_key,
        google_key,
        openrouter_transport,
        google_transport,
        configured_decision_model(),
        decision_transport,
    )
