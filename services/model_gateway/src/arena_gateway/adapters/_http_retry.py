"""Paylaşılan HTTP yeniden-deneme yardımcı modülü (C3 retry politikası).

``litellm_provider.LiveProviderAdapter`` içindeki politika birebir korunur:
yalnız 429/5xx ve ağ hataları yeniden denenir; en fazla 2 EK deneme, üstel
backoff (1-2-4 sn) ve sunucunun sayısal ``Retry-After`` başlığına saygı.
Mevcut LiveProviderAdapter'ın kendi kopyası bilinçli olarak dokunulmadan
bırakıldı; yeni sağlayıcı adaptörleri (anthropic/gemini/abonelik) bu tek
yardımcıyı tüketir.
"""

import asyncio
import httpx
from arena_kernel.errors import ArenaError

_RETRY_MAX_EXTRA_ATTEMPTS = 2
_RETRY_BACKOFF_SCHEDULE_SECONDS = (1.0, 2.0, 4.0)
_RETRYABLE_STATUS_CODES = (429, 500, 502, 503)

# Yetkilendirme hataları: yeniden denemek anlamsız (anahtar/oturum düzeltilmeli).
_AUTH_ERROR_STATUS_CODES = (401, 403)


def retry_delay(attempt_index: int, retry_after_header: str | None) -> float:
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


async def post_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, object],
    server_label: str,
) -> httpx.Response:
    """JSON gövdeli POST isteğini C3 politikasıyla gönderir.

    200 dönerse yanıtı aynen döndürür; tükenmiş retry / kalıcı hata durumunda
    ``ArenaError`` yükseltir (``GATEWAY_PROVIDER_UNREACHABLE`` ya da
    ``GATEWAY_PROVIDER_ERROR`` — 401/403 yeniden denenmez, retryable=False).
    """
    attempt = 0  # harcanan EK deneme sayısı
    while True:
        try:
            response = await client.post(url, headers=headers, json=payload)
        except httpx.RequestError as exc:
            if attempt >= _RETRY_MAX_EXTRA_ATTEMPTS:
                raise ArenaError(
                    code="GATEWAY_PROVIDER_UNREACHABLE",
                    message=f"Failed to communicate with {server_label}: {exc}",
                    retryable=True,
                ) from exc
            await asyncio.sleep(retry_delay(attempt, None))
            attempt += 1
            continue

        if response.status_code == 200:
            return response

        if response.status_code in _RETRYABLE_STATUS_CODES and attempt < _RETRY_MAX_EXTRA_ATTEMPTS:
            await asyncio.sleep(retry_delay(attempt, response.headers.get("Retry-After")))
            attempt += 1
            continue

        raise ArenaError(
            code="GATEWAY_PROVIDER_ERROR",
            message=f"{server_label} returned error status {response.status_code}: {response.text}",
            retryable=response.status_code in _RETRYABLE_STATUS_CODES,
            details={"status": response.status_code},
        )


def is_auth_status(status_code: int) -> bool:
    """HTTP 401/403: kimlik sorunu — yeniden deneme yerine düzeltme gerekir."""
    return status_code in _AUTH_ERROR_STATUS_CODES
