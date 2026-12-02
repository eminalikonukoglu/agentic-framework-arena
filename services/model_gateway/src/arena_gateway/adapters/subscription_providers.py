"""Abonelik (CLI OAuth) sağlayıcı adaptörleri: ChatGPT, Codex ve Claude Pro/Max.

Bu transportlar API anahtarı İSTEMEZ: kimlik, kullanıcının makinesindeki CLI
oturum dosyalarından okunur (``~/.codex/auth.json`` ve
``~/.claude/.credentials.json``). [4-01] fail-fast ilkesi: dosya yoksa / JSON
bozuksa / belirteç süresi dolmuşsa NET ``SubscriptionAuthError`` yükselir —
sessiz fallback YOK. Hata mesajları kullanıcıya düzeltme komutunu söyler
(``codex login`` / ``claude login``).

Taban URL'ler test edilebilirlik için ``<PREFIX>_BASE_URL`` ile
override edilebilir; token dosyası yolu ``<PREFIX>_OAUTH_FILE`` (veya
sözleşme gereği ``<PREFIX>_API_KEY``) ile verilir.
"""

from datetime import datetime, timezone
import base64
import json
import time
from pathlib import Path
from typing import Any
import httpx
from arena_contracts import CapabilityStatus, UsageRecord, UsageSource
from arena_gateway.adapters._http_retry import is_auth_status, post_json_with_retry
from arena_gateway.adapters._probe import probe_failed, probe_pending
from arena_gateway.adapters.anthropic_provider import (
    _ANTHROPIC_VERSION,
    anthropic_messages_result,
    convert_tools,
    split_system_messages,
)
from arena_gateway.domain.token_counter import count_tokens, token_counter_available
from arena_kernel.errors import ArenaError

_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

# Claude OAuth belirteçlerinin Messages API'de kabulü için gereken beta başlığı.
_CLAUDE_OAUTH_BETA = "oauth-2025-04-20"


class SubscriptionAuthError(ArenaError):
    """Abonelik CLI oturumu eksik/okunamaz/süresi dolmuş (yeniden giriş gerekir)."""

    def __init__(self, message: str) -> None:
        super().__init__(code="GATEWAY_SUBSCRIPTION_AUTH", message=message, retryable=False)


def _read_token_file(path: Path, *, login_command: str, label: str) -> dict[str, Any]:
    """Token dosyasını okur; eksik/bozuk durumda NET Türkçe hata yükseltir."""
    if not path.is_file():
        raise SubscriptionAuthError(
            f"{label} oturum dosyası bulunamadı: {path}. "
            f"Lütfen terminalde `{login_command}` komutunu çalıştırıp dosyanın oluşmasını "
            "sağlayın; sessiz fallback yapılmaz ([4-01])."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SubscriptionAuthError(
            f"{label} oturum dosyası okunamadı/JSON bozuk: {path} ({exc}). "
            f"Lütfen terminalde `{login_command}` komutuyla yeniden oturum açın; "
            "sessiz fallback yapılmaz ([4-01])."
        ) from exc
    if not isinstance(data, dict):
        raise SubscriptionAuthError(
            f"{label} oturum dosyası beklenmeyen biçimde: {path}. "
            f"Lütfen terminalde `{login_command}` komutuyla yeniden oturum açın; "
            "sessiz fallback yapılmaz ([4-01])."
        )
    return data


def _jwt_exp_epoch(token: str) -> float | None:
    """JWT ``exp`` iddiasını imzayı doğrulamadan okur (yalnız süre denetimi).

    Belirteç JWT değilse (üstelik bazı dosyalarda opak API anahtarıdır) None
    döner — o durumda süre denetimi yapılamaz ve belirteç kabul edilir;
    gerçek süre geçersizliği sunucunun 401'iyle net hata olur.
    """
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        exp = payload.get("exp")
        return float(exp) if exp is not None else None
    except (ValueError, TypeError):
        return None


def _raise_if_expired(exp_epoch: float | None, *, login_command: str, label: str) -> None:
    """Süresi geçmiş belirteçte NET hata: kullanıcıya ``login`` komutu söylenir."""
    if exp_epoch is None:
        return
    now = time.time()
    if exp_epoch <= now:
        expired_at = datetime.fromtimestamp(exp_epoch, tz=timezone.utc).isoformat()
        raise SubscriptionAuthError(
            f"{label} oturum belirtecinin süresi dolmuş (exp: {expired_at}). "
            f"Lütfen terminalde `{login_command}` komutunu çalıştırıp yeniden deneyin; "
            "sessiz fallback yapılmaz ([4-01])."
        )


def _remap_auth_error(exc: ArenaError, *, login_command: str, label: str) -> ArenaError:
    """Sağlayıcının 401/403 Yanıtı oturum hatasına çevrilir (login ipucuyla)."""
    status = (exc.details or {}).get("status") if isinstance(exc.details, dict) else None
    if status is not None and is_auth_status(int(status)):
        return SubscriptionAuthError(
            f"{label} oturumu sunucu tarafından reddedildi (HTTP {status}); belirteç "
            f"geçersiz/süresi dolmuş olabilir. Lütfen terminalde `{login_command}` "
            "komutunu çalıştırıp yeniden deneyin; sessiz fallback yapılmaz ([4-01])."
        )
    return exc


class _OpenAIResponsesSubscriptionAdapter:
    """``chatgpt.com/backend-api`` Responses API abonelik gövdesi (ortak temel).

    Codex ve ChatGPT abonelikleri aynı ``~/.codex/auth.json`` oturum dosyasını
    kullanır: ya dosyadaki ``OPENAI_API_KEY`` ya da ``tokens.access_token``
    (JWT, ``exp`` iddiasından süre denetimi) Bearer belirteci olur; ikisi de
    yoksa NET hata yükselir. Yanıt Responses API şemasındadır
    (``output[*].content[*]`` içinde ``output_text`` blokları).
    """

    login_command = "codex login"
    credential_label = "Codex"
    responses_path = "/responses"

    def __init__(
        self,
        base_url: str = "https://chatgpt.com/backend-api",
        oauth_file: str | None = None,
        model_id: str = "selected-model",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._oauth_file = Path(oauth_file).expanduser() if oauth_file else Path.home() / ".codex" / "auth.json"
        self.model_id = model_id
        self.timeout = timeout_seconds
    def _load_credentials(self) -> tuple[str, str | None]:
        """Oturum dosyasından (belirteç, hesap kimliği) çiftini okur.

        Öncelik: ``tokens.access_token`` (JWT, süre denetimli) →
        ``OPENAI_API_KEY`` (opak anahtar, süre denetimi yapılamaz).
        """
        data = _read_token_file(
            self._oauth_file, login_command=self.login_command, label=self.credential_label
        )
        tokens = data.get("tokens")
        if isinstance(tokens, dict) and tokens.get("access_token"):
            token = str(tokens["access_token"])
            _raise_if_expired(
                _jwt_exp_epoch(token), login_command=self.login_command, label=self.credential_label
            )
            account_id = str(tokens.get("account_id") or data.get("account_id") or "")
            return token, account_id or None
        api_key = data.get("OPENAI_API_KEY")
        if isinstance(api_key, str) and api_key.strip():
            return api_key.strip(), None
        raise SubscriptionAuthError(
            f"{self.credential_label} oturum dosyasında geçerli belirteç yok: {self._oauth_file}. "
            f"Lütfen terminalde `{self.login_command}` komutunu çalıştırıp yeniden deneyin; "
            "sessiz fallback yapılmaz ([4-01])."
        )

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Honest probe without any network call: local credential readability.

        Oturum dosyası okunabiliyorsa uç nokta ``pending_provider_probe``
        olarak bildirilir (gerçek özellikler ilk tamamlamada doğrulanır);
        okunamıyorsa dürüstçe ``failed`` döner — ağ çağrısı yapılmaz.
        """
        try:
            self._load_credentials()
        except ArenaError:
            return probe_failed()
        return probe_pending()

    @staticmethod
    def _to_responses_payload(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        """OpenAI sohbet mesajlarını Responses API ``input`` öğelerine çevirir.

        Sistem iletileri ``instructions`` alanına ayrılır; ``assistant`` iletileri
        ``output_text``, kullanıcı iletileri ``input_text`` blokları taşır.
        """
        instructions_parts: list[str] = []
        input_items: list[dict[str, Any]] = []
        for message in messages:
            role = str(message.get("role", "user"))
            content = message.get("content", "")
            if isinstance(content, list):  # multimodal içerik dizilerini tolere et
                content = " ".join(str(part) for part in content)
            text = str(content)
            if role == "system":
                instructions_parts.append(text)
            elif role == "assistant":
                input_items.append({"role": "assistant", "content": [{"type": "output_text", "text": text}]})
            else:
                input_items.append({"role": "user", "content": [{"type": "input_text", "text": text}]})
        return "\n\n".join(instructions_parts), input_items

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        """OpenAI tools sözlüğünü Responses API'nin yassı fonksiyon şekline çevirir."""
        if not tools:
            return None
        converted: list[dict[str, Any]] = []
        for tool in tools:
            function = tool.get("function") if isinstance(tool, dict) else None
            if isinstance(function, dict):
                converted.append(
                    {
                        "type": "function",
                        "name": str(function.get("name", "")),
                        "description": str(function.get("description", "")),
                        "parameters": function.get("parameters") or {"type": "object"},
                    }
                )
            elif isinstance(tool, dict) and tool.get("type") == "function" and "name" in tool:
                converted.append(tool)
        return converted or None

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform a non-streaming Responses API completion with the CLI session token."""
        start_time = time.monotonic()
        token, account_id = self._load_credentials()
        instructions, input_items = self._to_responses_payload(messages)
        body: dict[str, Any] = {
            "model": self.model_id,
            "input": input_items,
            "max_output_tokens": max_tokens,
            "temperature": temperature,
            "store": False,
        }
        if instructions:
            body["instructions"] = instructions
        converted_tools = self._convert_tools(tools)
        if converted_tools:
            body["tools"] = converted_tools

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        if account_id:
            headers["chatgpt-account-id"] = account_id

        endpoint = f"{self.base_url}{self.responses_path}"
        server_label = f"{self.credential_label} subscription backend"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await post_json_with_retry(
                    client, endpoint, headers=headers, payload=body, server_label=server_label
                )
        except ArenaError as exc:
            if exc.code == "GATEWAY_PROVIDER_ERROR":
                raise _remap_auth_error(
                    exc, login_command=self.login_command, label=self.credential_label
                ) from exc
            raise

        data = response.json()
        latency_ms = (time.monotonic() - start_time) * 1000
        return self._parse_response(data, prompt_text=self._prompt_text(messages), latency_ms=latency_ms)

    @staticmethod
    def _prompt_text(messages: list[dict[str, Any]]) -> str:
        return "".join(str(m.get("content", "")) for m in messages)

    def _parse_response(
        self, data: dict[str, Any], *, prompt_text: str, latency_ms: float
    ) -> dict[str, Any]:
        """Responses API yanıtını gateway'lerin tek yanıt sözlüğüne çevirir."""
        status = data.get("status")
        if status == "incomplete":
            reason = str((data.get("incomplete_details") or {}).get("reason") or status)
            raise ArenaError(
                code="TRUNCATED_OUTPUT",
                message=(
                    f"Provider output was truncated for model '{self.model_id}' "
                    f"(status=incomplete, reason={reason}); reduce the requested output size."
                ),
                retryable=False,
            )

        text_parts: list[str] = []
        for item in data.get("output") or []:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            for block in item.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "output_text":
                    text_parts.append(str(block.get("text", "")))
        text = "".join(text_parts)

        raw_usage = data.get("usage") or {}
        if "input_tokens" in raw_usage:
            prompt_tokens = int(raw_usage.get("input_tokens", 0))
            completion_tokens = int(raw_usage.get("output_tokens", 0))
            reasoning_tokens = int((raw_usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0)) or None
            cached_tokens = int((raw_usage.get("input_tokens_details") or {}).get("cached_tokens", 0)) or None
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
            "id": str(data.get("id") or "resp_subscription"),
            "model": str(data.get("model") or self.model_id),
            "choices": [
                {"message": {"role": "assistant", "content": text}, "finish_reason": status}
            ],
            "usage": usage,
            # ``response_format`` Responses backend'i tarafından kabul edilmez —
            # sessizce düşürülür (C4) ve dürüstçe raporlanır.
            "forwarded_parameters": {"temperature": True, "response_format": False},
            "latency_ms": latency_ms,
        }


class CodexSubscriptionAdapter(_OpenAIResponsesSubscriptionAdapter):
    """``~/.codex/auth.json`` → ``chatgpt.com/backend-api/codex/responses``.

    Codex CLI oturumuyla (ChatGPT Plus/Pro aboneliği) tamamlama yapar;
    API anahtarı gerekmez, süre dolmuş JWT için ``codex login`` istenir.
    """

    responses_path = "/codex/responses"
    login_command = "codex login"
    credential_label = "Codex"


class ChatGPTSubscriptionAdapter(_OpenAIResponsesSubscriptionAdapter):
    """``~/.codex/auth.json`` (ChatGPT oturumu) → ``chatgpt.com/backend-api/responses``.

    Codex olmayan ChatGPT abonelik yolu: aynı oturum dosyası, codex olmayan
    backend yanıtı. Süre dolmuş belirteç için komut yine ``codex login``'dir —
    oturum dosyasını yazan CLI budur.
    """

    responses_path = "/responses"
    login_command = "codex login"
    credential_label = "ChatGPT"


class ClaudeSubscriptionAdapter:
    """``~/.claude/.credentials.json`` → ``api.anthropic.com/v1/messages``.

    Claude Pro/Max aboneliği: OAuth belirteci ``Authorization: Bearer`` ile ve
    ``anthropic-beta: oauth-2025-04-20`` başlığıyla iletilir. Dosya biçimi
    tolere edilir: hem ``{"claudeAiOauth": {"accessToken", "expiresAt", ...}}``
    hem de düz ``{"accessToken", "expiresAt", ...}`` şekilleri kabul edilir.
    """

    login_command = "claude login"
    credential_label = "Claude"

    def __init__(
        self,
        base_url: str = "https://api.anthropic.com",
        oauth_file: str | None = None,
        model_id: str = "selected-model",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._oauth_file = (
            Path(oauth_file).expanduser()
            if oauth_file
            else Path.home() / ".claude" / ".credentials.json"
        )
        self.model_id = model_id
        self.timeout = timeout_seconds

    def _load_access_token(self) -> str:
        """OAuth belirtecini okur; ``expiresAt`` (epoch ms veya ISO) süresini denetler."""
        data = _read_token_file(
            self._oauth_file, login_command=self.login_command, label=self.credential_label
        )
        # Hem iç içe {"claudeAiOauth": {...}} hem düz şekil tolere edilir.
        nested = data.get("claudeAiOauth")
        container = nested if isinstance(nested, dict) else data
        token = container.get("accessToken")
        if not isinstance(token, str) or not token.strip():
            raise SubscriptionAuthError(
                f"Claude oturum dosyasında geçerli OAuth belirteci yok: {self._oauth_file}. "
                f"Lütfen terminalde `{self.login_command}` komutunu çalıştırıp yeniden deneyin; "
                "sessiz fallback yapılmaz ([4-01])."
            )
        expires_at = container.get("expiresAt")
        exp_epoch: float | None = None
        if isinstance(expires_at, (int, float)):
            exp_epoch = float(expires_at) / 1000.0  # Claude dosyası epoch MİLİSANİYE yazar
        elif isinstance(expires_at, str) and expires_at.strip():
            try:
                exp_epoch = datetime.fromisoformat(
                    expires_at.strip().replace("Z", "+00:00")
                ).timestamp()
            except ValueError:
                exp_epoch = None  # ayrıştırılamayan biçim: süre denetimi yapılamaz
        _raise_if_expired(exp_epoch, login_command=self.login_command, label=self.credential_label)
        return token.strip()

    async def probe(self) -> dict[str, CapabilityStatus]:
        """Honest probe without any network call: local credential readability."""
        try:
            self._load_access_token()
        except ArenaError:
            return probe_failed()
        return probe_pending()

    async def complete(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 4096,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform a non-streaming Messages API completion with the OAuth bearer token.

        Mesaj/sistem dönüştürmesi ve yanıt/usage ayrıştırma, API anahtarlı
        ``AnthropicProviderAdapter`` ile PAYLAŞILIR (tek doğruluk kaynağı);
        fark yalnız kimlik başlıklarıdır (Bearer + OAuth beta).
        """
        start_time = time.monotonic()
        token = self._load_access_token()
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

        headers = {
            "Authorization": f"Bearer {token}",
            "anthropic-version": _ANTHROPIC_VERSION,
            "anthropic-beta": _CLAUDE_OAUTH_BETA,
            "content-type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await post_json_with_retry(
                    client,
                    f"{self.base_url}/v1/messages",
                    headers=headers,
                    payload=body,
                    server_label="Claude subscription backend",
                )
        except ArenaError as exc:
            if exc.code == "GATEWAY_PROVIDER_ERROR":
                raise _remap_auth_error(
                    exc, login_command=self.login_command, label=self.credential_label
                ) from exc
            raise

        data = response.json()
        prompt_text = "\n".join(filter(None, (system_text, *(str(m.get("content", "")) for m in messages))))
        latency_ms = (time.monotonic() - start_time) * 1000
        return anthropic_messages_result(
            data,
            fallback_model=self.model_id,
            prompt_text=prompt_text,
            latency_ms=latency_ms,
            id_prefix="resp_claude_sub",
        )
