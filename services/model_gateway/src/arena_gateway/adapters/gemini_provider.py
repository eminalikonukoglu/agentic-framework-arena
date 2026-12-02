"""Google Generative Language API (Gemini) provider adapter (multi-provider plan, A1).

``POST {base}/models/{model}:generateContent`` ucunu konuşur: kimlik
``x-goog-api-key`` başlığıyla iletilir, OpenAI tarzı mesaj listesi
``contents/parts`` gövdesine çevrilir (sistem iletisi ``systemInstruction``
alanına ayrılır) ve yanıtın ``usageMetadata`` sayaçları
(``promptTokenCount``/``candidatesTokenCount``) ``provider_reported`` kaynakla
UsageRecord'a dönüşür (ADR-0006). ``probe()`` ADR-0005 gereği dürüsttür.
"""

from typing import Any
import time
import httpx
from arena_contracts import CapabilityStatus, UsageRecord, UsageSource
from arena_gateway.adapters._http_retry import post_json_with_retry
from arena_gateway.adapters.anthropic_provider import flatten_content
from arena_gateway.domain.token_counter import count_tokens, token_counter_available
from arena_kernel.errors import ArenaError

_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

# OpenAI rol adlarının Gemini karşılıkları ("assistant" → "model").
_GEMINI_ROLES = {"user": "user", "assistant": "model", "model": "model"}


def split_system_and_contents(
    messages: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Sistem iletilerini ``systemInstruction``'a, kalanını ``contents``'a çevirir.

    Dönüş: ``(systemInstruction veya None, contents listesi)``. Gemini rolleri
    yalnız ``user``/``model`` olabilir; bilinmeyen roller ``user``'a eşlenir.
    """
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role", "user"))
        text = flatten_content(message.get("content", ""))
        if role == "system":
            system_parts.append(text)
            continue
        gemini_role = _GEMINI_ROLES.get(role, "user")
        contents.append({"role": gemini_role, "parts": [{"text": text}]})
    system_instruction = {"parts": [{"text": "\n\n".join(system_parts)}]} if system_parts else None
    return system_instruction, contents


def convert_tools(tools: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """OpenAI function tools sözlüğünü Gemini ``functionDeclarations``'a çevirir."""
    if not tools:
        return None
    declarations: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        if isinstance(function, dict):
            declarations.append(
                {
                    "name": str(function.get("name", "")),
                    "description": str(function.get("description", "")),
                    "parameters": function.get("parameters") or {"type": "object"},
                }
            )
        elif "parameters" in tool and "name" in tool:  # zaten Gemini sözlüğü
            declarations.append({"name": tool["name"], "description": tool.get("description", ""), "parameters": tool["parameters"]})
    return {"functionDeclarations": declarations} if declarations else None


def gemini_generate_content_result(
    data: dict[str, Any],
    *,
    fallback_model: str,
    prompt_text: str,
    latency_ms: float,
) -> dict[str, Any]:
    """``generateContent`` yanıtını gateway'lerin tek yanıt sözlüğüne çevirir.

    ``finishReason == "MAX_TOKENS"`` ayrık ``TRUNCATED_OUTPUT`` hatası olur;
    ``usageMetadata`` yoksa BPE türetilmiş/estimated sayıma düşer (dürüst
    etiket, [4-06]).
    """
    candidates = data.get("candidates") or []
    first = candidates[0] if candidates else {}
    finish_reason = first.get("finishReason")
    if finish_reason == "MAX_TOKENS":
        raise ArenaError(
            code="TRUNCATED_OUTPUT",
            message=(
                f"Provider output was truncated for model '{fallback_model}' "
                "(finishReason=MAX_TOKENS); reduce the requested output size."
            ),
            retryable=False,
        )

    parts = ((first.get("content") or {}).get("parts")) or []
    text = "".join(
        str(part.get("text", "")) for part in parts if isinstance(part, dict)
    )

    raw_usage = data.get("usageMetadata") or {}
    if "promptTokenCount" in raw_usage:
        prompt_tokens = int(raw_usage.get("promptTokenCount", 0))
        completion_tokens = int(raw_usage.get("candidatesTokenCount", 0))
        reasoning_tokens = int(raw_usage.get("thoughtsTokenCount", 0)) or None
        cached_tokens = int(raw_usage.get("cachedContentTokenCount", 0)) or None
        usage_source = UsageSource.PROVIDER_REPORTED
    elif token_counter_available():
        prompt_tokens = count_tokens(prompt_text)
        completion_tokens = count_tokens(text)
        reasoning_tokens = None
        cached_tokens = None
        usage_source = UsageSource.DERIVED
    else:
        prompt_tokens = max(1, (len(prompt_text) + 3) // 4)
        completion_tokens = max(1, (len(text) + 3) // 4)
        reasoning_tokens = None
        cached_tokens = None
        usage_source = UsageSource.ESTIMATED

    usage = UsageRecord(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,  # Strict no double count
        reasoning_tokens=reasoning_tokens,
        cached_prompt_tokens=cached_tokens,
        usage_source=usage_source,
    )

    return {
        "id": str(data.get("responseId") or f"gemini-{time.monotonic():.0f}"),
        "model": str(data.get("modelVersion") or fallback_model),
        "choices": [
            {"message": {"role": "assistant", "content": text}, "finish_reason": finish_reason}
        ],
        "usage": usage,
        # ``response_format`` generateContent şemasında karşılıksızdır —
        # sessizce düşürülür (C4) ve dürüstçe raporlanır.
        "forwarded_parameters": {"temperature": True, "response_format": False},
        "latency_ms": latency_ms,
    }


class GeminiProviderAdapter:
    """Sends physical requests to the Google Generative Language API."""

    def __init__(
        self,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        api_key: str = "",
        model_id: str = "selected-model",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_id = model_id
        self.timeout = timeout_seconds

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Probe the Gemini endpoint honestly (ADR-0005: no unverified claims).

        Reachability is verified with a lightweight ``GET /v1beta/models``
        request; per-feature capabilities stay ``PENDING_PROVIDER_PROBE`` until
        an actual feature is exercised during a run.
        """
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.base_url}/models", headers={"x-goog-api-key": self._api_key}
                )
        except httpx.RequestError:
            return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}
        if response.status_code != 200:
            return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}
        return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform non-streaming completion against ``models/{id}:generateContent``.

        Mesaj listesi ``contents/parts``'a çevrilir; sistem iletileri
        ``systemInstruction``'a ayrılır. ``response_format`` Gemini şemasında
        karşılıksız olduğu için gönderilmez (C4, ``forwarded_parameters`` ile
        raporlanır). Retry politikası C3: yalnız 429/5xx ve ağ hataları.
        """
        start_time = time.monotonic()
        system_instruction, contents = split_system_and_contents(messages)
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_instruction is not None:
            body["systemInstruction"] = system_instruction
        converted_tools = convert_tools(tools)
        if converted_tools:
            body["tools"] = converted_tools

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await post_json_with_retry(
                client,
                f"{self.base_url}/models/{self.model_id}:generateContent",
                headers={"x-goog-api-key": self._api_key, "content-type": "application/json"},
                payload=body,
                server_label="Gemini API",
            )

        data = response.json()
        prompt_text = "".join(str(m.get("content", "")) for m in messages)
        latency_ms = (time.monotonic() - start_time) * 1000
        return gemini_generate_content_result(
            data,
            fallback_model=self.model_id,
            prompt_text=prompt_text,
            latency_ms=latency_ms,
        )
