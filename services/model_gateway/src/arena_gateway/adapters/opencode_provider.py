"""ivmeX/OpenCode server adapter (F1.4 alternative transport).

Routes LLM completions through an OpenCode server using HTTP Basic auth.
Primary path is a temporary OpenCode session whose assistant message carries
the *provider-reported* exact token usage (ADR-0006 gold standard). When that
flow is unavailable, the stateless one-shot generate endpoint
(``POST /api/experimental/generate/text``) is used and token counts are derived
with the open-source tiktoken BPE tokenizer instead of any heuristic.
Useful when the platform credential lives inside the OpenCode server instead of
being exposed to the arena directly (ADR-0003: single provider credential).
"""

from datetime import datetime, timezone
import asyncio
import base64
import json
import time
from typing import Any
import httpx
from arena_contracts import CapabilityStatus, UsageRecord, UsageSource
from arena_gateway.domain.token_counter import count_tokens, token_counter_available
from arena_kernel.errors import ArenaError

_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

# The OpenCode server occasionally reloads its model registry; during that window a
# known-good model ref resolves as 404. Retry the same ref with a short backoff
# before giving up (C2: sessiz server-default düşüşü kaldırıldı — net ArenaError).
_MODEL_404_RETRY_ATTEMPTS = 2
_MODEL_404_RETRY_BACKOFF_SECONDS = 2.0

# Session akışının (create→prompt→wait→list) TOPLAM süre bütçesi (sn): zincir bu
# bütçeye sığar; bütçe bitince kalan süreyle tek stateless deneme yapılır.
_SESSION_DEADLINE_SECONDS = 120.0
# Geçici oturumun silinmesi (üretimin sunucuda durdurulması) için best-effort,
# bütçeden bağımsız kısa üst sınır (cleanup tamamlanmalı, beklemeye girmez).
_SESSION_CLEANUP_TIMEOUT_SECONDS = 5.0


class OpenCodeServerAdapter:
    """Sends completions through an OpenCode server (Basic auth)."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:4096",
        username: str = "opencode",
        password: str = "",
        model_id: str = "genel",
        provider_id: str = "genel",
        timeout_seconds: float = 180.0,
        session_deadline_seconds: float = _SESSION_DEADLINE_SECONDS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._username = username
        self._password = password
        self.model_id = model_id
        self.provider_id = provider_id
        self.timeout = timeout_seconds
        # create→prompt→wait→list zincirinin ve ardından gelen tek stateless
        # denemenin toplamda uymak zorunda olduğu süre bütçesi (sn).
        self.session_deadline = session_deadline_seconds

    def _auth_header(self) -> dict[str, str]:
        raw = f"{self._username}:{self._password}".encode()
        return {"Authorization": "Basic " + base64.b64encode(raw).decode()}

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Probe the OpenCode server: reachable + model list serves as the health check."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(f"{self.base_url}/api/model", headers=self._auth_header())
        except httpx.RequestError:
            return {key: CapabilityStatus.FAILED for key in _PROBE_CAPABILITIES}
        if response.status_code != 200:
            return {key: CapabilityStatus.FAILED for key in _PROBE_CAPABILITIES}
        return {key: CapabilityStatus.PENDING_PROVIDER_PROBE for key in _PROBE_CAPABILITIES}

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform a one-shot completion. ``temperature``/``max_tokens``/``tools``/
        ``response_format`` are accepted for interface parity but are NOT forwarded —
        the server's request schemas (session prompt: ``text``; stateless generate:
        ``prompt`` + ``model``) expose none of them, so server-side defaults apply.
        Instead of a silent drop this is reported via the response's
        ``forwarded_parameters`` flag; the configured model ref *is* forwarded on
        the stateless path, and the session path reports the model the server
        actually used through the response's ``model`` value."""
        start_time = time.monotonic()
        prompt = self._render_prompt(messages)
        deadline = start_time + self.session_deadline

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await self._session_complete(client, prompt, deadline)
            if response is None:
                if time.monotonic() >= deadline:
                    raise ArenaError(
                        code="GATEWAY_DEADLINE_EXCEEDED",
                        message=(
                            f"OpenCode session flow exhausted the {self.session_deadline:.0f}s "
                            "deadline; no budget is left for the stateless fallback attempt."
                        ),
                        retryable=True,
                    )
                response = await self._stateless_complete(client, prompt, deadline)

        response["latency_ms"] = (time.monotonic() - start_time) * 1000
        return response

    @staticmethod
    def _within_deadline(request: Any, deadline: float | None) -> Any:
        """İsteği deadline'a kalan sürede çalıştırır (bütçe None ise sınırsız bekler).

        asyncio düzeyinde kesme tercih edildi: ``httpx.MockTransport`` per-request
        timeout'u uygulamaz, ancak ``wait_for`` gerçek event-loop süresiyle çalışır.
        """
        if deadline is None:
            return request
        return asyncio.wait_for(request, timeout=max(deadline - time.monotonic(), 0.0))

    async def _session_complete(
        self, client: httpx.AsyncClient, prompt: str, deadline: float
    ) -> dict[str, Any] | None:
        """Complete through a temporary session and return provider-reported usage.

        Returns ``None`` when the session flow is unavailable so the caller can fall
        back to the stateless derived-usage path. The whole chain must fit inside
        ``deadline``; a wait that runs out of budget aborts here and the temporary
        session is deleted in ``finally`` — this also stops the server-side
        generation — after which the caller performs exactly one stateless attempt.
        """
        headers = self._auth_header()
        session_id: str | None = None
        try:
            created = await self._within_deadline(
                client.post(f"{self.base_url}/api/session", headers=headers, json={"title": "arena-usage"}),
                deadline,
            )
            if created.status_code != 200:
                return None
            session_id = str(created.json().get("data", {}).get("id") or "")
            if not session_id:
                return None

            prompted = await self._within_deadline(
                client.post(
                    f"{self.base_url}/api/session/{session_id}/prompt", headers=headers, json={"text": prompt}
                ),
                deadline,
            )
            if prompted.status_code != 200:
                return None

            waited = await self._within_deadline(
                client.post(f"{self.base_url}/api/experimental/session/{session_id}/wait", headers=headers),
                deadline,
            )
            if not (200 <= waited.status_code < 300):  # the wait endpoint replies 204 No Content
                return None

            listed = await self._within_deadline(
                client.get(f"{self.base_url}/api/session/{session_id}/message", headers=headers),
                deadline,
            )
            if listed.status_code != 200:
                return None
            payload = listed.json()
            items = payload.get("data") if isinstance(payload, dict) else payload
            if not isinstance(items, list):
                return None
            assistants = [m for m in items if isinstance(m, dict) and m.get("type") == "assistant"]
            if not assistants:
                return None
            assistant = assistants[-1]

            tokens = assistant.get("tokens") or {}
            input_tokens = int(tokens.get("input") or 0)
            output_tokens = int(tokens.get("output") or 0)
            reasoning_tokens = int(tokens.get("reasoning") or 0)
            cache = tokens.get("cache") or {}
            cached_tokens = int(cache.get("read") or 0)
            if not input_tokens and not output_tokens:
                return None  # no real usage recorded: treat as unavailable

            content_parts = [
                str(part.get("text", ""))
                for part in assistant.get("content", [])
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            model_ref = assistant.get("model") or {}
            model_label = f"{model_ref.get('providerID', '')}/{model_ref.get('id', '')}".strip("/") or "server-default"
            cost_value = assistant.get("cost")
            return {
                "id": str(assistant.get("id", "")),
                "model": model_label,
                "choices": [{"message": {"content": "".join(content_parts)}}],
                "usage": UsageRecord(
                    prompt_tokens=input_tokens,
                    completion_tokens=output_tokens,
                    total_tokens=input_tokens + output_tokens,
                    reasoning_tokens=reasoning_tokens,
                    cached_prompt_tokens=cached_tokens,
                    usage_source=UsageSource.PROVIDER_REPORTED,
                    cost=float(cost_value) if isinstance(cost_value, (int, float)) else None,
                ),
                # Session prompt gövdesi şemada yalnızca ``text`` alanı taşıdığından
                # model/temperature iletilmez; sunucunun fiilen kullandığı model
                # yukarıdaki ``model`` alanında dürüstçe raporlanır.
                "forwarded_parameters": {"model": False, "temperature": False},
            }
        except (httpx.RequestError, ValueError, KeyError, TypeError, TimeoutError):
            return None
        finally:
            if session_id:
                try:  # best-effort cleanup of the temporary session (also stops generation)
                    await client.delete(
                        f"{self.base_url}/api/session/{session_id}",
                        headers=headers,
                        timeout=_SESSION_CLEANUP_TIMEOUT_SECONDS,
                    )
                except httpx.RequestError:
                    pass

    async def _stateless_complete(
        self, client: httpx.AsyncClient, prompt: str, deadline: float
    ) -> dict[str, Any]:
        """One-shot stateless generation with BPE-derived token counts (fallback path).

        The configured model ref is forwarded; if the server cannot resolve it
        (404 on the initial attempt and every retry) this raises a distinct
        ArenaError instead of silently running on the server-default model
        (single-model lock, C2). Everything must fit inside ``deadline``.
        """
        model_forwarded = bool(self.model_id and self.provider_id)
        body: dict[str, Any] = {"prompt": prompt}
        if model_forwarded:
            body["model"] = {"id": self.model_id, "providerID": self.provider_id}
        try:
            response = await self._within_deadline(
                client.post(
                    f"{self.base_url}/api/experimental/generate/text",
                    headers={**self._auth_header(), "Content-Type": "application/json"},
                    json=body,
                ),
                deadline,
            )
        except httpx.RequestError as exc:
            raise ArenaError(
                code="GATEWAY_PROVIDER_UNREACHABLE",
                message=f"Failed to communicate with OpenCode server: {exc}",
                retryable=True,
            ) from exc
        except TimeoutError as exc:
            raise ArenaError(
                code="GATEWAY_DEADLINE_EXCEEDED",
                message=f"OpenCode call exceeded the {self.session_deadline:.0f}s deadline: {exc}",
                retryable=True,
            ) from exc
        if response.status_code == 404 and model_forwarded:
            # First retry the exact same model ref: a 404 right after a server
            # restart is usually the registry reload, not a real miss.
            resolved = False
            for attempt in range(_MODEL_404_RETRY_ATTEMPTS):
                delay = _MODEL_404_RETRY_BACKOFF_SECONDS * (attempt + 1)
                if deadline is not None and time.monotonic() + delay >= deadline:
                    break  # bütçe kalmadı: aynı-ref deneme yapılamaz, sessiz düşüş yok
                await asyncio.sleep(delay)
                try:
                    response = await self._within_deadline(
                        client.post(
                            f"{self.base_url}/api/experimental/generate/text",
                            headers={**self._auth_header(), "Content-Type": "application/json"},
                            json=body,
                        ),
                        deadline,
                    )
                except httpx.RequestError as exc:
                    raise ArenaError(
                        code="GATEWAY_PROVIDER_UNREACHABLE",
                        message=f"Failed to communicate with OpenCode server: {exc}",
                        retryable=True,
                    ) from exc
                except TimeoutError as exc:
                    raise ArenaError(
                        code="GATEWAY_DEADLINE_EXCEEDED",
                        message=f"OpenCode call exceeded the {self.session_deadline:.0f}s deadline: {exc}",
                        retryable=True,
                    ) from exc
                if response.status_code != 404:
                    resolved = True
                    break
            if not resolved:
                # The server could not resolve the requested model ref: DO NOT fall
                # back to the server's default model silently — fail loudly so the
                # single-model lock (F-06) stays honest.
                raise ArenaError(
                    code="GATEWAY_MODEL_UNRESOLVED",
                    message=(
                        "OpenCode server could not resolve the configured model ref "
                        f"'{self.model_id}/{self.provider_id}' (404 on every attempt); "
                        "refusing to fall back to the server-default model. Fix the model configuration."
                    ),
                    retryable=False,
                )

        if response.status_code != 200:
            raise ArenaError(
                code="GATEWAY_PROVIDER_ERROR",
                message=f"OpenCode server returned status {response.status_code}: {response.text}",
                retryable=response.status_code in (429, 500, 502, 503),
                details={"status": response.status_code},
            )

        try:
            data = response.json()
            content = str(data["data"]["text"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ArenaError(
                code="GATEWAY_PROVIDER_ERROR",
                message=f"OpenCode server returned an unexpected payload: {exc}",
                retryable=False,
            )

        # The stateless endpoint does not report provider usage: derive exact token
        # counts with the open-source tiktoken BPE tokenizer (o200k_base). [4-06]:
        # BPE hazır değilse chars/4 heuristiği "exact" DEĞİLDİR — "estimated"
        # etiketlenir ve EXACT_USAGE_SOURCES dışında kalır (exact:false dürüstlük).
        prompt_tokens = count_tokens(prompt)
        completion_tokens = count_tokens(content)
        usage = UsageRecord(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            usage_source=UsageSource.DERIVED if token_counter_available() else UsageSource.ESTIMATED,
        )

        return {
            "id": f"opencode-{datetime.now(timezone.utc).timestamp():.0f}",
            # Sessiz server-default düşüşü kaldırıldığı için burada ya iletilen ref
            # kullanılmıştır ya da ref hiç yapılandırılmamıştır (o durumda sunucu
            # kendi varsayılanıyla cevap verir ve bu dürüstçe raporlanır).
            "model": self.model_id if model_forwarded else "server-default",
            "choices": [{"message": {"content": content}}],
            "usage": usage,
            "forwarded_parameters": {"model": model_forwarded, "temperature": False},
        }

    @staticmethod
    def _render_prompt(messages: list[dict[str, Any]]) -> str:
        """Flatten an OpenAI-style message list into a single prompt string."""
        parts: list[str] = []
        for message in messages:
            role = str(message.get("role", "user"))
            content = message.get("content", "")
            if isinstance(content, list):  # tolerate multimodal content arrays
                content = " ".join(str(part) for part in content)
            if role == "system":
                parts.append(f"Instructions:\n{content}")
            else:
                parts.append(str(content))
        return "\n\n".join(parts)
