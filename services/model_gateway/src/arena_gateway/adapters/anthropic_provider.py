"""Anthropic Messages API live provider adapter (multi-provider plan, A1).

OpenAI uyumlu ``/chat/completions`` yerine Anthropic'in yerel ``/v1/messages``
şemasını konuşur: ``x-api-key`` + ``anthropic-version: 2023-06-01`` başlıkları,
sistem iletisinin ``messages`` listesinden ayrıştırılıp ``system`` alanına
taşınması ve yanıttaki ``usage.input_tokens/output_tokens`` sayaçlarının
``provider_reported`` kaynakla UsageRecord'a dönüşümü (ADR-0006 altın standart).
``probe()`` ADR-0005 gereği dürüsttür: yalnız uç noktanın erişilebilirliğini
doğrular, özellik iddiaları gerçek bir tamamlama exercised edilene kadar
``pending_provider_probe`` kalır.
"""

from typing import Any
import time
import httpx
from arena_contracts import CapabilityStatus, UsageRecord, UsageSource
from arena_gateway.adapters._http_retry import post_json_with_retry
from arena_gateway.domain.token_counter import count_tokens, token_counter_available
from arena_kernel.errors import ArenaError

_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

_ANTHROPIC_VERSION = "2023-06-01"


def flatten_content(content: Any) -> str:
    """OpenAI tarzı içerik alanını düz metne indirger (çok parçalı listeleri tolere eder)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "".join(parts)
    return str(content)


def split_system_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Sistem iletilerini ``messages`` listesinden ayırır (Anthropic şeması).

    Dönüş: ``(birleştirilmiş system metni, {"role","content"} ileti listesi)``.
    Anthropic yalnız ``user``/``assistant`` rollerini kabul eder; bilinmeyen
    roller sessizce ``user``'a eşlenir (sistem metni zaten ayrıldığı için bu
    kayıp bilgi taşımaz).
    """
    system_parts: list[str] = []
    converted: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role", "user"))
        text = flatten_content(message.get("content", ""))
        if role == "system":
            system_parts.append(text)
            continue
        converted.append({"role": role if role in ("user", "assistant") else "user", "content": text})
    return "\n\n".join(system_parts), converted


def convert_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """OpenAI tools sözlüğünü Anthropic sözlüğüne çevirir; None/boş → None.

    ``{"type": "function", "function": {...}}`` → ``{"name", "description",
    "input_schema"}``; zaten Anthropic sözlüğünde olanlar (``input_schema``
    alanlı) oldugu gibi geçirilir.
    """
    if not tools:
        return None
    converted: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        if isinstance(function, dict):
            converted.append(
                {
                    "name": str(function.get("name", "")),
                    "description": str(function.get("description", "")),
                    "input_schema": function.get("parameters") or {"type": "object"},
                }
            )
        elif "input_schema" in tool:
            converted.append(tool)
    return converted or None


def anthropic_messages_result(
    data: dict[str, Any],
    *,
    fallback_model: str,
    prompt_text: str,
    latency_ms: float,
    id_prefix: str = "resp_anthropic",
) -> dict[str, Any]:
    """Anthropic ``/v1/messages`` yanıtını gateway'lerin tek yanıt sözlüğüne çevirir.

    ``stop_reason == "max_tokens"`` ayrık ``TRUNCATED_OUTPUT`` hatası olur;
    usage sağlayıcı raporlu değilse BPE türetilmiş/estimated sayıma düşer (dürüst
    etiket, [4-06]).
    """
    stop_reason = data.get("stop_reason")
    if stop_reason == "max_tokens":
        raise ArenaError(
            code="TRUNCATED_OUTPUT",
            message=(
                f"Provider output was truncated for model '{fallback_model}' "
                "(stop_reason=max_tokens); reduce the requested output size."
            ),
            retryable=False,
        )

    content_parts = [
        str(block.get("text", ""))
        for block in data.get("content", [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    text = "".join(content_parts)

    raw_usage = data.get("usage") or {}
    completion_text = text
    if "input_tokens" in raw_usage:
        prompt_tokens = int(raw_usage.get("input_tokens", 0))
        completion_tokens = int(raw_usage.get("output_tokens", 0))
        reasoning_tokens = int(raw_usage.get("reasoning_tokens", 0)) or None
        cached_tokens = int(raw_usage.get("cache_read_input_tokens", 0)) or None
        usage_source = UsageSource.PROVIDER_REPORTED
    elif token_counter_available():
        prompt_tokens = count_tokens(prompt_text)
        completion_tokens = count_tokens(completion_text)
        reasoning_tokens = None
        cached_tokens = None
        usage_source = UsageSource.DERIVED
    else:
        prompt_tokens = max(1, (len(prompt_text) + 3) // 4)
        completion_tokens = max(1, (len(completion_text) + 3) // 4)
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
        "id": str(data.get("id") or f"{id_prefix}-{time.monotonic():.0f}"),
        "model": str(data.get("model") or fallback_model),
        "choices": [
            {"message": {"role": "assistant", "content": text}, "finish_reason": stop_reason}
        ],
        "usage": usage,
        # response_format Anthropic Messages API'de karşılıksızdır — sessizce
        # düşürülür (C4) ve bu dürüstçe raporlanır.
        "forwarded_parameters": {"temperature": True, "response_format": False},
        "latency_ms": latency_ms,
    }


class AnthropicProviderAdapter:
    """Sends physical requests to the Anthropic Messages API without secret leaking."""

    def __init__(
        self,
        base_url: str = "https://api.anthropic.com/v1",
        api_key: str = "",
        model_id: str = "selected-model",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_id = model_id
        self.timeout = timeout_seconds

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Probe the Anthropic endpoint honestly (ADR-0005: no unverified claims).

        Reachability is verified with a lightweight ``GET /v1/models`` request;
        per-feature capabilities stay ``PENDING_PROVIDER_PROBE`` until an actual
        feature is exercised during a run.
        """
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(f"{self.base_url}/models", headers=self._headers())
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
        """Perform non-streaming completion against ``POST /v1/messages``.

        Sistem iletisi ``messages`` listesinden ayrılıp ``system`` alanına
        taşınır; ``response_format`` Anthropic'te karşılıksız olduğu için
        gönderilmez (C4, ``forwarded_parameters`` ile raporlanır). Retry
        politikası C3: yalnız 429/5xx ve ağ hataları.
        """
        start_time = time.monotonic()
        system_text, converted_messages = split_system_messages(messages)
        body: dict[str, Any] = {
            "model": self.model_id,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": converted_messages,
        }
        if system_text:
            body["system"] = system_text
        converted_tools = convert_tools(tools)
        if converted_tools:
            body["tools"] = converted_tools

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await post_json_with_retry(
                client,
                f"{self.base_url}/messages",
                headers=self._headers(),
                payload=body,
                server_label="Anthropic API",
            )

        data = response.json()
        prompt_text = "\n".join(filter(None, (system_text, *(str(m.get("content", "")) for m in messages))))
        latency_ms = (time.monotonic() - start_time) * 1000
        return anthropic_messages_result(
            data,
            fallback_model=self.model_id,
            prompt_text=prompt_text,
            latency_ms=latency_ms,
        )
