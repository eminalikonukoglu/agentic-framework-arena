"""Arena REST API HTTP istemcisi.

Tüm MCP araçları bu istemci üzerinden REST kontrol düzlemini çağırır
(POST uçları 201/202 döndürür — ikisi de başarı sayılır). API erişilemezse
araçlar net Türkçe hata metni döndürür ("API çalışmıyor — run_system.bat ile
başlatın"); sessiz fallback YOK.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from arena_mcp import config


class RestError(Exception):
    """Araçlara kadar taşınan, kullanıcıya gösterilebilir REST hatası."""

    def __init__(self, message: str, *, code: str = "REST_ERROR", status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def _unwrap_api_error(payload: Any, status_code: int) -> str:
    """API hata zarfını (code/message/detail) okunur Türkçe metne indirger."""
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("detail") or ""
        code = payload.get("code") or ""
        prefix = f"[{code}] " if code else ""
        if message:
            return f"{prefix}{message} (HTTP {status_code})"
    return f"API isteği başarısız (HTTP {status_code})."


class ArenaRestClient:
    """Arena REST kontrol düzlemine ince sarma; hata dönüşümü tek yerde."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport  # testler MockTransport enjekte eder
        self._client: httpx.Client | None = None

    def _ensure_client(self) -> httpx.Client:
        if self._client is None:
            headers = {"Accept": "application/json"}
            token = config.api_token()
            if token:
                headers["Authorization"] = f"Bearer {token}"
            self._client = httpx.Client(
                base_url=config.api_base_url(),
                timeout=config.timeout_seconds(),
                headers=headers,
                transport=self._transport,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def request(self, method: str, path: str, *, params: dict[str, Any] | None = None, json_body: Any = None) -> Any:
        """Tek REST çağrısı; 2xx → çözümlü gövde, 2xx boş → {}. Diğerleri RestError."""
        try:
            response = self._ensure_client().request(method, path, params=params, json=json_body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout) as exc:
            raise RestError(
                f"{config.API_UNAVAILABLE_TR} (ARENA_API_URL={config.api_base_url()}; {type(exc).__name__})",
                code="API_UNAVAILABLE",
            ) from exc
        except httpx.HTTPError as exc:  # beklenmeyen taşıma hatası — yine net metin
            raise RestError(
                f"{config.API_UNAVAILABLE_TR} (ARENA_API_URL={config.api_base_url()}; {type(exc).__name__})",
                code="API_UNAVAILABLE",
            ) from exc
        if 200 <= response.status_code < 300:
            if response.status_code == 204 or not response.content:
                return {}
            try:
                return response.json()
            except ValueError as exc:
                return {"raw_text": response.text}
        # API zarfı JSON değilse (proxy/HTML) ham metni kısaltarak koru.
        try:
            payload: Any = response.json()
        except ValueError:
            payload = {"message": response.text[:200]}
        raise RestError(_unwrap_api_error(payload, response.status_code), code="API_ERROR", status=response.status_code)

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, params: dict[str, Any] | None = None, json_body: Any = None) -> Any:
        return self.request("POST", path, params=params, json_body=json_body)

    def get_text(self, path: str) -> str:
        """Markdown gibi metin uçları için (report.md); 2xx → düz metin."""
        try:
            response = self._ensure_client().get(path)
        except httpx.HTTPError as exc:
            raise RestError(
                f"{config.API_UNAVAILABLE_TR} (ARENA_API_URL={config.api_base_url()}; {type(exc).__name__})",
                code="API_UNAVAILABLE",
            ) from exc
        if 200 <= response.status_code < 300:
            return response.text
        try:
            payload: Any = response.json()
        except ValueError:
            payload = {"message": response.text[:200]}
        raise RestError(_unwrap_api_error(payload, response.status_code), code="API_ERROR", status=response.status_code)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)
