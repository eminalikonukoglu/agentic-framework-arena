"""Provider factory: builds the right adapter from ``<PREFIX>_`` environment variables.

Supported prefixes: ``ARENA_PROVIDER`` (benchmark gateway) and ``ARENA_DESIGN``
(task design). Transports:

- ``openai`` (default): OpenAI-compatible ``/chat/completions`` endpoint.
- ``opencode``: ivmeX/OpenCode server (HTTP Basic auth; the API key is the
  server password, ``<PREFIX>_MODEL`` selects the model id).
- unconfigured: ``None`` — no ``<PREFIX>_API_KEY`` at all, or (``ARENA_DESIGN``
  only) a key without an explicit ``<PREFIX>_MODEL``; the latter mirrors the
  dashboard's ``design_model_configured`` check so the single-model lock is
  never satisfied by a placeholder.
"""

import os

from arena_gateway.adapters.litellm_provider import LiveProviderAdapter
from arena_gateway.adapters.mock_provider import MockProvider
from arena_gateway.adapters.opencode_provider import OpenCodeServerAdapter

Provider = LiveProviderAdapter | OpenCodeServerAdapter | MockProvider

# Transport bazlı varsayılan uç noktalar (``<PREFIX>_BASE_URL`` verilmezse kullanılır).
_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "opencode": "http://127.0.0.1:4096",
}

_KNOWN_TRANSPORTS = frozenset(_DEFAULT_BASE_URLS)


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
    if not api_key:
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
    transport = (os.environ.get(f"{prefix}_TRANSPORT", "") or "openai").strip().lower()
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
    return LiveProviderAdapter(
        base_url=base_url, api_key=api_key, model_id=model_id,
        timeout_seconds=timeout_seconds if timeout_seconds is not None else 60.0,
    )
