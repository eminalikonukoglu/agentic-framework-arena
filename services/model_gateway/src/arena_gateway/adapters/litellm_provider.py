"""LiteLLM and OpenAI-compatible live Provider Adapter (F1.4, F1.5, ADR-003)."""

from datetime import datetime, timezone
import asyncio
import time
from typing import Any, AsyncIterator
import httpx
from arena_contracts import CapabilityStatus, UsageRecord, UsageSource
from arena_gateway.domain.token_counter import count_tokens, token_counter_available
from arena_kernel.errors import ArenaError

_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

# Küçük retry politikası (C3): yalnız 429/5xx ve ağ hataları yeniden denenir;
# en fazla 2 EK deneme, üstel backoff (1-2-4 sn) ve sunucunun Retry-After
# başlığına saygı (başlık varsa onun değeri kullanılır).
_RETRY_MAX_EXTRA_ATTEMPTS = 2
_RETRY_BACKOFF_SCHEDULE_SECONDS = (1.0, 2.0, 4.0)
_RETRYABLE_STATUS_CODES = (429, 500, 502, 503)


class LiveProviderAdapter:
    """Sends physical requests to LLM endpoints without secret leaking or silent fallback."""

    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        model_id: str = "selected-model",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_id = model_id
        self.timeout = timeout_seconds

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Probe the provider endpoint honestly (ADR-0005: no unverified claims).

        Reachability is verified with a lightweight ``GET /models`` request; the
        per-feature capabilities stay ``PENDING_PROVIDER_PROBE`` until an actual
        feature is exercised during a run.
        """
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
        except httpx.RequestError:
            return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}
        if response.status_code != 200:
            return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}
        # Endpoint reachable: model listing works, per-feature claims remain unverified
        # until the first real completion exercises them.
        return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform non-streaming completion measuring latency and extracting token usage.

        ``max_tokens`` serbestçe geçilebilir (task-design üst bandı 8000'e kadar).
        Retryable 429/5xx ve ağ hataları yukarıdaki küçük retry politikasıyla
        tüketilir; ``finish_reason == "length"`` yanıtı ayırt edilebilir
        ``TRUNCATED_OUTPUT`` hatasına dönüşür.
        """
        start_time = time.monotonic()
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
        if response_format is not None:
            payload["response_format"] = response_format

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            attempt = 0  # harcanan EK deneme sayısı
            while True:
                try:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                except httpx.RequestError as exc:
                    if attempt >= _RETRY_MAX_EXTRA_ATTEMPTS:
                        raise ArenaError(
                            code="GATEWAY_PROVIDER_UNREACHABLE",
                            message=f"Failed to communicate with provider: {exc}",
                            retryable=True,
                        ) from exc
                    await asyncio.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue

                if response.status_code == 200:
                    break

                if response.status_code == 400 and "response_format" in payload:
                    # Sağlayıcı response_format'ı tanımıyorsa sessizce yok say
                    # (C4): yalın gövdeyle bir kez tekrar dene (ek deneme hakkı harcanmaz).
                    payload.pop("response_format")
                    continue

                if response.status_code in _RETRYABLE_STATUS_CODES and attempt < _RETRY_MAX_EXTRA_ATTEMPTS:
                    await asyncio.sleep(self._retry_delay(attempt, response.headers.get("Retry-After")))
                    attempt += 1
                    continue

                raise ArenaError(
                    code="GATEWAY_PROVIDER_ERROR",
                    message=f"Provider returned error status {response.status_code}: {response.text}",
                    retryable=response.status_code in _RETRYABLE_STATUS_CODES,
                    details={"status": response.status_code},
                )

        data = response.json()
        latency_ms = (time.monotonic() - start_time) * 1000

        choices = data.get("choices") or []
        finish_reason = str((choices[0] or {}).get("finish_reason")) if choices else "None"
        if finish_reason == "length":
            # Çıktı max_tokens'ta kesildi: gizlice kısa içerik döndürme yerine
            # çağıranın ayırt edebileceği ayrık hata (task-design: DESIGN_TRUNCATED).
            raise ArenaError(
                code="TRUNCATED_OUTPUT",
                message=(
                    f"Provider output was truncated for model '{self.model_id}' "
                    "(finish_reason=length); reduce the requested output size."
                ),
                retryable=False,
            )

        raw_usage = data.get("usage", {})
        prompt_text = "".join(str(m.get("content", "")) for m in messages)
        completion_text = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content", ""))
        if "prompt_tokens" in raw_usage:
            prompt_tokens = int(raw_usage.get("prompt_tokens", 0))
            completion_tokens = int(raw_usage.get("completion_tokens", 0))
            usage_source = UsageSource.PROVIDER_REPORTED
        elif token_counter_available():
            # Provider did not report usage: derive counts with the open-source
            # tiktoken BPE tokenizer instead of reporting zeros.
            prompt_tokens = count_tokens(prompt_text)
            completion_tokens = count_tokens(completion_text)
            usage_source = UsageSource.DERIVED
        else:
            # [4-06] BPE hazır değilse chars/4 heuristiği "exact" DEĞİLDİR —
            # opencode yolundaki düzeltme burada da uygulanır (denetim bulgusu:
            # litellm yolu sessizce chars/4 sayıp "derived/kesin" etiketi
            # giydiriyordu). Dürüst etiket: "estimated".
            prompt_tokens = max(1, (len(prompt_text) + 3) // 4)
            completion_tokens = max(1, (len(completion_text) + 3) // 4)
            usage_source = UsageSource.ESTIMATED
        total_tokens = prompt_tokens + completion_tokens  # Strict no double count

        usage = UsageRecord(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            usage_source=usage_source,
        )

        return {
            "id": data.get("id", "resp_live"),
            "model": self.model_id,
            "choices": data.get("choices", []),
            "usage": usage,
            "latency_ms": latency_ms,
        }

    @staticmethod
    def _retry_delay(attempt_index: int, retry_after_header: str | None) -> float:
        """Retry gecikmesi: sayısal ``Retry-After`` başlığına saygı; yoksa üstel
        backoff takvimi (1-2-4 sn). HTTP-date biçimli başlıklar desteklenmez,
        o durumda takvime düşer."""
        if retry_after_header:
            try:
                value = float(retry_after_header)
            except ValueError:
                pass  # sayısal değil (ör. HTTP-date): üstel backoff'a düş
            else:
                if value >= 0:
                    return value
        schedule = _RETRY_BACKOFF_SCHEDULE_SECONDS
        return schedule[min(attempt_index, len(schedule) - 1)]
