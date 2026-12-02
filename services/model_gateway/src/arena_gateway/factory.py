"""Provider factory: builds the right adapter from ``<PREFIX>_`` environment variables.

Supported prefixes: ``ARENA_PROVIDER`` (benchmark gateway) and ``ARENA_DESIGN``
(task design). Transports (multi-provider plan, kanonik env sözleşmesi):

- ``openai`` (default): OpenAI-compatible ``/chat/completions`` endpoint.
- ``anthropic``: Anthropic Messages API (``x-api-key`` + ``anthropic-version``).
- ``gemini``: Google Generative Language API (``x-goog-api-key``).
- ``opencode``: ivmeX/OpenCode server (HTTP Basic auth; the API key is the
  server password, ``<PREFIX>_MODEL`` selects the model id).
- ``chatgpt-subscription`` / ``codex-subscription``: ChatGPT/Codex CLI oturum
  dosyası (``~/.codex/auth.json``) → chatgpt.com backend Responses API.
- ``claude-subscription``: Claude Pro/Max CLI oturum dosyası
  (``~/.claude/.credentials.json``) → Messages API + OAuth beta başlığı.

Abonelik transportlarında ``<PREFIX>_API_KEY`` bir anahtar değil OAuth token
dosyasının yoludur (boşsa CLI'nın varsayılan yolu kullanılır; ayrıca
``<PREFIX>_OAUTH_FILE`` ile override edilebilir) ve adaptör ``API_KEY`` yokken
de kurulabilir — kimlik yerel dosyadandır. Dosya yoksa/süresi dolsa hata
adaptör ilk kullanımda net şekilde yükselir ([4-01] fail-fast).

- unconfigured: ``None`` — API anahtarı gerektiren transportlarda hiç
  ``<PREFIX>_API_KEY`` yoksa, ya da (``ARENA_DESIGN`` only) bir anahtar varken
  explicit ``<PREFIX>_MODEL`` yoksa; ikincisi dashboard'un
  ``design_model_configured`` kontrolünü yansıtır ki tek-model kilidi
  placeholder'la asla sağlanmasın.
"""

import os

from arena_gateway.adapters.anthropic_provider import AnthropicProviderAdapter
from arena_gateway.adapters.gemini_provider import GeminiProviderAdapter
from arena_gateway.adapters.litellm_provider import LiveProviderAdapter
from arena_gateway.adapters.mock_provider import MockProvider
from arena_gateway.adapters.opencode_provider import OpenCodeServerAdapter
from arena_gateway.adapters.subscription_providers import (
    ChatGPTSubscriptionAdapter,
    ClaudeSubscriptionAdapter,
    CodexSubscriptionAdapter,
)

Provider = (
    LiveProviderAdapter
    | AnthropicProviderAdapter
    | GeminiProviderAdapter
    | OpenCodeServerAdapter
    | ChatGPTSubscriptionAdapter
    | CodexSubscriptionAdapter
    | ClaudeSubscriptionAdapter
    | MockProvider
)

# Transport bazlı varsayılan uç noktalar (``<PREFIX>_BASE_URL`` verilmezse kullanılır).
_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "opencode": "http://127.0.0.1:4096",
    # Codex ve ChatGPT abonelikleri aynı backend'i paylaşır (yol adaptörde ayrışır).
    "chatgpt-subscription": "https://chatgpt.com/backend-api",
    "codex-subscription": "https://chatgpt.com/backend-api",
    # Claude OAuth ucunun /v1/messages yolu adaptörde eklenir.
    "claude-subscription": "https://api.anthropic.com",
}

_KNOWN_TRANSPORTS = frozenset(_DEFAULT_BASE_URLS)

# Kimlik yerel CLI oturum dosyasından okunan transportlar: API_KEY zorunlu DEĞİL.
_SUBSCRIPTION_TRANSPORTS = frozenset(
    {"chatgpt-subscription", "codex-subscription", "claude-subscription"}
)


def build_provider(prefix: str, default_model: str | None = None) -> Provider | None:
    """Build a provider adapter from environment variables, or ``None`` when unconfigured.

    The literal ``"selected-model"`` placeholder survives only on the legacy
    ``ARENA_PROVIDER`` path; other prefixes require an explicit model id.

    Gece döngüsü [4-01]: BİLİNMEYEN transport (ör. "grpc", yazım hatası) artık
    SESSİZCE ``api.openai.com``'a düşmez — API anahtarını yanlış sunucuya
    gönderebilecek bu yol, startup'ta ValueError ile patlar (fail-fast);
    hata mesajı geçerli değerleri listeler.
    """
    api_key = os.environ.get(f"{prefix}_API_KEY", "")
    transport = (os.environ.get(f"{prefix}_TRANSPORT", "") or "openai").strip().lower()
    is_subscription = transport in _SUBSCRIPTION_TRANSPORTS
    # Abonelik transportlarında kimlik yerel CLI dosyasındandır: API_KEY boşsa da
    # adaptör kurulur (API_KEY verilmişse bu bir yol olarak yorumlanır).
    if not api_key and not is_subscription:
        return None
    model_id = os.environ.get(f"{prefix}_MODEL", "").strip()
    if not model_id and prefix == "ARENA_PROVIDER":
        model_id = os.environ.get("ARENA_MODEL_ID", "")  # legacy variable name
    if not model_id and prefix == "ARENA_PROVIDER":
        model_id = default_model or "selected-model"  # legacy placeholder, yalnız bu yolda
    if not model_id:
        # API_KEY var + MODEL yok (ör. ARENA_DESIGN): tek-model kilidi bozulmasın
        # diye sağlayıcı kurulmaz; çağıran kendi fallback'ine karar verir.
        return None
    if transport not in _KNOWN_TRANSPORTS:
        raise ValueError(
            f"{prefix}_TRANSPORT='{transport}' tanımlı değil — geçerli değerler: "
            f"{sorted(_KNOWN_TRANSPORTS)}. Sessiz fallback kaldırıldı ([4-01]): "
            "anahtar yanlış sunucuya gönderilmeden yapılandırma düzeltilmeli."
        )
    base_url = os.environ.get(f"{prefix}_BASE_URL", "").strip() or _DEFAULT_BASE_URLS[transport]
    # Plan dokümanında (build-plan F4.x) vaat edilen request timeout ayarı artık
    # GERÇEK: `ARENA_<PREFIX>_REQUEST_TIMEOUT_MS` adaptör bütçesini geçersiz kılar
    # (önceki davranışta timeout sabit kodluydu, env okunmuyordu — denetim bulgusu).
    timeout_ms_raw = os.environ.get(f"{prefix}_REQUEST_TIMEOUT_MS", "").strip()
    timeout_seconds: float | None = None
    if timeout_ms_raw:
        try:
            timeout_ms = float(timeout_ms_raw)
        except ValueError as exc:
            raise ValueError(
                f"{prefix}_REQUEST_TIMEOUT_MS='{timeout_ms_raw}' sayısal olmalı (milisaniye)."
            ) from exc
        if not 1000.0 <= timeout_ms <= 1_800_000.0:
            raise ValueError(f"{prefix}_REQUEST_TIMEOUT_MS 1000–1800000 ms aralığında olmalı (girilen: {timeout_ms:g}).")
        timeout_seconds = timeout_ms / 1000.0
    if transport == "opencode":
        return OpenCodeServerAdapter(
            base_url=base_url,
            username=os.environ.get(f"{prefix}_OPENCODE_USER", "opencode"),
            password=api_key,
            model_id=model_id,
            provider_id=os.environ.get(f"{prefix}_OPENCODE_PROVIDER_ID", model_id),
            timeout_seconds=timeout_seconds if timeout_seconds is not None else 180.0,
        )
    if transport == "anthropic":
        return AnthropicProviderAdapter(
            base_url=base_url,
            api_key=api_key,
            model_id=model_id,
            timeout_seconds=timeout_seconds if timeout_seconds is not None else 60.0,
        )
    if transport == "gemini":
        return GeminiProviderAdapter(
            base_url=base_url,
            api_key=api_key,
            model_id=model_id,
            timeout_seconds=timeout_seconds if timeout_seconds is not None else 60.0,
        )
    if is_subscription:
        # Abonelik sözleşmesi: API_KEY abonelik transportlarında OAuth token
        # dosyasının YOLUDUR; <PREFIX>_OAUTH_FILE varsa o kazanır, ikisi de
        # boşsa adaptör CLI'nın varsayılan dosya yolunu kullanır.
        oauth_file = os.environ.get(f"{prefix}_OAUTH_FILE", "").strip() or api_key.strip() or None
        adapter_kwargs = {
            "base_url": base_url,
            "oauth_file": oauth_file,
            "model_id": model_id,
            "timeout_seconds": timeout_seconds if timeout_seconds is not None else 60.0,
        }
        if transport == "codex-subscription":
            return CodexSubscriptionAdapter(**adapter_kwargs)
        if transport == "chatgpt-subscription":
            return ChatGPTSubscriptionAdapter(**adapter_kwargs)
        return ClaudeSubscriptionAdapter(**adapter_kwargs)
    return LiveProviderAdapter(
        base_url=base_url, api_key=api_key, model_id=model_id,
        timeout_seconds=timeout_seconds if timeout_seconds is not None else 60.0,
    )
