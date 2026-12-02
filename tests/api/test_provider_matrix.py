"""A4 doğrulama: çoklu sağlayıcı transport matrisi (ağ çağrısı YOK).

Plan: ``docs/plans/multi-provider-mcp-plan.md`` — Kanonik Çevre Değişkeni
Sözleşmesi bölümü. Her transport için:

- ``<PREFIX>_TRANSPORT`` env değişkeniyle ``arena_gateway.factory.build_provider``
  doğru adaptör TİPİNİ kurmalı (``isinstance`` sözleşmesi),
- bilinmeyen transport ve aralık dışı ``<PREFIX>_REQUEST_TIMEOUT_MS`` fail-fast
  olmalı (ValueError, Türkçe mesaj),
- abonelik transportları token dosyası yollarını okumalı; eksik/bozuk/süresi
  dolmuş dosyada NET hata (``codex login`` / ``claude login`` ipucu) vermeli —
  sessiz fallback yok ([4-01]).

PYTHONPATH kuralı: ``run_system.bat`` ile aynı (repo kökü + ``*/src``).
A1'in bir transportu henüz gelmemişse ilgili test ``pytest.skip`` ile geçer
("A1 henüz tamamlamadı") — hatalı DEĞİL, beklenen paralel geliştirme durumu.
"""

from __future__ import annotations

import asyncio
import base64
import importlib
import json
import os
import pathlib
import sys
import time

import pytest

# --- PYTHONPATH kuralı (run_system.bat ile aynı) ----------------------------
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for _rel in (
    "packages/kernel/src",
    "packages/contracts/python/src",
    "packages/worker-sdk/python/src",
    "packages/shared-tool-sdk/src",
    "services/experiment_controller/src",
    "services/model_gateway/src",
    "services/tool_broker/src",
    "services/builder/src",
    "services/telemetry/src",
    "services/evaluation/src",
    "services/recommendation/src",
    "services/artifact_exporter/src",
    "apps/api/src",
    "apps/cli/src",
):
    _p = str(_REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from arena_gateway import factory as factory_mod  # noqa: E402

# Kanonik sözleşme: transport → adaptör modülü + beklenen sınıf adı.
# A1 henüz yazmamışsa import ModuleNotFoundError verir → test skip olur.
_EXPECTED: dict[str, tuple[str, str]] = {
    "openai": ("arena_gateway.adapters.litellm_provider", "LiveProviderAdapter"),
    "anthropic": ("arena_gateway.adapters.anthropic_provider", "AnthropicProviderAdapter"),
    "gemini": ("arena_gateway.adapters.gemini_provider", "GeminiProviderAdapter"),
    "opencode": ("arena_gateway.adapters.opencode_provider", "OpenCodeServerAdapter"),
    "chatgpt-subscription": (
        "arena_gateway.adapters.subscription_providers",
        "ChatGPTSubscriptionAdapter",
    ),
    "codex-subscription": (
        "arena_gateway.adapters.subscription_providers",
        "CodexSubscriptionAdapter",
    ),
    "claude-subscription": (
        "arena_gateway.adapters.subscription_providers",
        "ClaudeSubscriptionAdapter",
    ),
}

ALL_TRANSPORTS = list(_EXPECTED)

_SKIP_MSG = "A1 henüz tamamlamadı"

# Abonelik transportlarının beklenen ``login`` ipucu (plan §Kanonik sözleşme).
_LOGIN_HINT: dict[str, str] = {
    "chatgpt-subscription": "codex login",
    "codex-subscription": "codex login",
    "claude-subscription": "claude login",
}

_PAST_EPOCH = 1_000_000_000  # 2001 — her zaman süresi geçmiş


def _resolve_class(transport: str) -> tuple[type, str]:
    """Transport için beklenen adaptör sınıfını çözer; A1 yoksa ModuleNotFoundError."""
    module_name, class_name = _EXPECTED[transport]
    module = importlib.import_module(module_name)
    cls = getattr(module, class_name, None)
    if cls is None:
        available = sorted(n for n, o in vars(module).items() if isinstance(o, type))
        pytest.fail(
            f"{transport!r}: beklenen adaptör sınıfı {class_name!r} {module_name} içinde yok "
            f"(mevcut: {available})."
        )
    return cls, f"{module_name}.{class_name}"


def _resolve_or_skip(transport: str) -> tuple[type, str]:
    try:
        return _resolve_class(transport)
    except ModuleNotFoundError:
        pytest.skip(f"{_SKIP_MSG}: {transport!r} adaptör modülü yok")
        raise  # pragma: no cover — pytest.skip dönüşte raise edilir


def _set_env(monkeypatch: pytest.MonkeyPatch, prefix: str, transport: str, **extra: str) -> None:
    monkeypatch.setenv(f"{prefix}_TRANSPORT", transport)
    monkeypatch.setenv(f"{prefix}_API_KEY", "test-anahtari")
    monkeypatch.setenv(f"{prefix}_MODEL", "test-model")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def _clear_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(("ARENA_PROVIDER_", "ARENA_DESIGN_", "ARENA_MODEL_ID")):
            monkeypatch.delenv(name, raising=False)


def _build(
    monkeypatch: pytest.MonkeyPatch,
    transport: str,
    prefix: str = "ARENA_PROVIDER",
    **extra: str,
):
    _clear_provider_env(monkeypatch)
    _set_env(monkeypatch, prefix, transport, **extra)
    provider = factory_mod.build_provider(prefix)
    assert provider is not None, f"{transport}: env kurulu ama build_provider None döndü"
    return provider


# --- 1) Transport matrisi: fabrika doğru adaptör TİPİNİ kurmalı -------------


@pytest.mark.parametrize("transport", ALL_TRANSPORTS)
def test_factory_builds_expected_adapter_type(monkeypatch: pytest.MonkeyPatch, transport: str) -> None:
    if transport not in factory_mod._KNOWN_TRANSPORTS:  # noqa: SLF001 — sözleşme denetimi
        pytest.skip(f"{_SKIP_MSG}: {transport!r} henüz factory'e kayıtlı değil")
    cls, where = _resolve_or_skip(transport)

    provider = _build(monkeypatch, transport)
    assert isinstance(provider, cls), (
        f"{transport}: beklenen adaptör tipi {cls.__name__} ({where}), "
        f"gerçekte {type(provider).__name__}"
    )


def test_factory_default_base_urls_match_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Plan sözleşmesi: her transportun kodda tanımlı varsayılan ucu vardır."""
    expectations = {
        "openai": "api.openai.com",
        "anthropic": "api.anthropic.com",
        "gemini": "generativelanguage.googleapis.com",
        "opencode": "127.0.0.1:4096",
        "chatgpt-subscription": "chatgpt.com/backend-api",
        "codex-subscription": "chatgpt.com/backend-api",
        "claude-subscription": "api.anthropic.com",
    }
    for transport, host in expectations.items():
        if transport not in factory_mod._KNOWN_TRANSPORTS:  # noqa: SLF001
            pytest.skip(f"{_SKIP_MSG}: {transport!r} henüz factory'e kayıtlı değil")
        provider = _build(monkeypatch, transport)
        assert host in provider.base_url, f"{transport}: varsayılan base_url {host} içermeli"


def test_factory_design_prefix_builds_with_explicit_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sözleşme PREFIX'leri yalnız benchmark'a değil: ARENA_DESIGN da kurabilmeli."""
    provider = _build(monkeypatch, "openai", prefix="ARENA_DESIGN")
    assert type(provider).__name__ == "LiveProviderAdapter"


def test_subscription_builds_without_api_key_using_default_cli_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Abonelik sözleşmesi: kimlik CLI dosyasındandır — API_KEY olmadan da kurulur."""
    monkeypatch.delenv("ARENA_PROVIDER_API_KEY", raising=False)
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("ARENA_PROVIDER_TRANSPORT", "codex-subscription")
    monkeypatch.setenv("ARENA_PROVIDER_MODEL", "test-model")
    provider = factory_mod.build_provider("ARENA_PROVIDER")
    assert type(provider).__name__ == "CodexSubscriptionAdapter"
    assert str(provider._oauth_file).replace("/", "\\").endswith(".codex\\auth.json") or str(
        provider._oauth_file
    ).endswith(".codex/auth.json"), f"Beklenen varsayılan CLI yolu: {provider._oauth_file}"


def test_subscription_oauth_file_env_overrides_api_key_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """``<PREFIX>_OAUTH_FILE`` varsa ``<PREFIX>_API_KEY`` yolundan kazanır."""
    override = tmp_path / "override.json"
    provider = _build(
        monkeypatch,
        "codex-subscription",
        **{"ARENA_PROVIDER_OAUTH_FILE": str(override), "ARENA_PROVIDER_API_KEY": str(tmp_path / "other.json")},
    )
    assert pathlib.Path(provider._oauth_file) == override


# --- 2) Fail-fast: bilinmeyen transport -------------------------------------


@pytest.mark.parametrize("prefix", ["ARENA_PROVIDER", "ARENA_DESIGN"])
def test_unknown_transport_fails_fast_turkish(monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    _clear_provider_env(monkeypatch)
    _set_env(monkeypatch, prefix, "grpc")
    with pytest.raises(ValueError) as excinfo:
        factory_mod.build_provider(prefix)
    message = str(excinfo.value)
    assert "grpc" in message
    assert "tanımlı değil" in message, "Hata mesajı Türkçe 'tanımlı değil' içermeli (fail-fast sözleşmesi)"
    for valid in ("openai", "opencode"):
        assert valid in message, f"Hata mesajı geçerli değerleri listelemeli ({valid} yok)"


# --- 3) Fail-fast: REQUEST_TIMEOUT_MS aralık denetimi -----------------------


@pytest.mark.parametrize("raw", ["500", "2000000", "abc"])
def test_request_timeout_out_of_range_fails_fast(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    _clear_provider_env(monkeypatch)
    _set_env(monkeypatch, "ARENA_PROVIDER", "openai", **{"ARENA_PROVIDER_REQUEST_TIMEOUT_MS": raw})
    with pytest.raises(ValueError, match="REQUEST_TIMEOUT_MS"):
        factory_mod.build_provider("ARENA_PROVIDER")


def test_request_timeout_valid_value_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _build(monkeypatch, "openai", **{"ARENA_PROVIDER_REQUEST_TIMEOUT_MS": "5000"})
    # Adaptörün kamu alanı ``timeout`` (saniye); fabrika ms→s dönüşümü yapar.
    observed = getattr(provider, "timeout", None)
    assert observed == pytest.approx(5.0), f"REQUEST_TIMEOUT_MS=5000 → 5.0 sn beklenirdi, gelen: {observed!r}"


# --- 4) Yapılandırılmamış davranış korunur (sessiz fallback yok ama None OK) -


def test_unconfigured_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.delenv("ARENA_PROVIDER_API_KEY", raising=False)
    assert factory_mod.build_provider("ARENA_PROVIDER") is None


# --- 5) Abonelik token dosyası yolları (tmp_path, ağ YOK) --------------------


@pytest.fixture()
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Token dosyası hataları ağdan ÖNCE verilmeli — httpx'e sızma olursa test patlar."""

    def _blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(
            "Ağ çağrısı yapıldı — token dosyası hatası herhangi bir HTTP isteğinden önce verilmeli."
        )

    import httpx

    for name in ("post", "get", "request", "stream", "head", "delete", "put", "patch"):
        if hasattr(httpx, name):
            monkeypatch.setattr(httpx, name, _blocked)
    for client_cls in ("Client", "AsyncClient"):
        client = getattr(httpx, client_cls, None)
        if client is not None:
            for method in ("request", "send", "post", "get", "stream", "build_request"):
                monkeypatch.setattr(client, method, _blocked, raising=False)


def _raise_auth_error_via_complete(provider: object) -> None:
    """Token denetimini gerçek kullanım yolundan tetikler: ``complete()``.

    Sözleşme ([4-01]): eksik/bozuk/süresi dolmuş oturum dosyası, ilk tamamlama
    çağrısında HERHANGİ bir ağ isteğinden ÖNCE net hata ile patlamalı.
    """
    asyncio.run(provider.complete([{"role": "user", "content": "ping"}]))  # type: ignore[attr-defined]


def _b64url(payload: dict[str, object]) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return raw


@pytest.mark.parametrize("transport", ("chatgpt-subscription", "codex-subscription", "claude-subscription"))
def test_subscription_missing_token_file_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, no_network: None, transport: str
) -> None:
    cls, _where = _resolve_or_skip(transport)
    provider = _build(monkeypatch, transport, **{"ARENA_PROVIDER_API_KEY": str(tmp_path / "yok" / "auth.json")})
    assert isinstance(provider, cls)

    with pytest.raises(Exception) as excinfo:  # noqa: PT011 — net hata sözleşmesi (tip altta ayrıca)
        _raise_auth_error_via_complete(provider)
    message = str(excinfo.value)
    # Net yönlendirme: hata kullanıcının ne yapacağını söylemeli (login ipucu).
    assert "login" in message.lower(), (
        f"{transport}: eksik token dosyasında 'login' yönlendirmesi geçmeli (mesaj: {message[:200]!r})"
    )


@pytest.mark.parametrize("transport", ("chatgpt-subscription", "codex-subscription", "claude-subscription"))
def test_subscription_malformed_token_file_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, no_network: None, transport: str
) -> None:
    cls, _where = _resolve_or_skip(transport)
    bad = tmp_path / "auth.json"
    bad.write_text("{{ bozuk-json !!", encoding="utf-8")
    provider = _build(monkeypatch, transport, **{"ARENA_PROVIDER_API_KEY": str(bad)})
    assert isinstance(provider, cls)

    with pytest.raises(Exception) as excinfo:  # noqa: PT011
        _raise_auth_error_via_complete(provider)
    message = str(excinfo.value)
    assert message, f"{transport}: bozuk token dosyasında mesaj boş"
    assert "ağ çağrısı yapıldı" not in message, "Bozuk dosya hatası ağ çağrısından önce verilmeli"


def _make_expired_codex_jwt(secret_marker: str | None = None) -> str:
    """3 parçalı, süresi geçmiş (exp) JWT benzeri belirteç."""
    signature = secret_marker or "imza"
    return f"h.{_b64url({'exp': _PAST_EPOCH})}.{signature}"


@pytest.mark.parametrize("transport", ("chatgpt-subscription", "codex-subscription", "claude-subscription"))
def test_subscription_expired_token_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, no_network: None, transport: str
) -> None:
    """Süre dolmuş token → net hata + ``codex login`` / ``claude login`` ipucu."""
    cls, _where = _resolve_or_skip(transport)
    token_file = tmp_path / "auth.json"
    if transport == "claude-subscription":
        payload: dict[str, object] = {
            "claudeAiOauth": {"accessToken": "eski-token", "expiresAt": _PAST_EPOCH * 1000}
        }  # Claude dosyası epoch MİLİSANİYE yazar
    else:
        payload = {"tokens": {"access_token": _make_expired_codex_jwt(), "account_id": "acc-1"}}
    token_file.write_text(json.dumps(payload), encoding="utf-8")
    provider = _build(monkeypatch, transport, **{"ARENA_PROVIDER_API_KEY": str(token_file)})
    assert isinstance(provider, cls)

    with pytest.raises(Exception) as excinfo:  # noqa: PT011
        _raise_auth_error_via_complete(provider)
    message = str(excinfo.value)
    assert _LOGIN_HINT[transport] in message, (
        f"{transport}: süresi dolmuş token için '{_LOGIN_HINT[transport]}' ipucu geçmeli "
        f"(mesaj: {message[:200]!r})"
    )


def test_subscription_token_file_contents_are_not_logged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, no_network: None
) -> None:
    """Süresi dolmuş belirteç hatası, belirteç değerini mesaja sızdırmamalı."""
    cls, _where = _resolve_or_skip("codex-subscription")
    secret = "SUPER_GIZLI_TOKEN_DEGERI"
    token_file = tmp_path / "auth.json"
    token_file.write_text(
        json.dumps({"tokens": {"access_token": _make_expired_codex_jwt(secret), "account_id": "acc-1"}}),
        encoding="utf-8",
    )
    provider = _build(monkeypatch, "codex-subscription", **{"ARENA_PROVIDER_API_KEY": str(token_file)})
    assert isinstance(provider, cls)

    with pytest.raises(Exception) as excinfo:  # noqa: PT011
        _raise_auth_error_via_complete(provider)
    assert secret not in str(excinfo.value), "Hata mesajı belirteç değerini düz metin sızdırmamalı"


def test_subscription_valid_non_expired_token_passes_auth_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, no_network: None
) -> None:
    """Geçerli (süresi memleketten ileride) JWT → kimlik kapısı geçilir; yol ağa gider."""
    cls, _where = _resolve_or_skip("codex-subscription")
    token_file = tmp_path / "auth.json"
    future_exp = int(time.time()) + 3600
    token = f"h.{_b64url({'exp': future_exp})}.imza"
    token_file.write_text(
        json.dumps({"tokens": {"access_token": token, "account_id": "acc-1"}}), encoding="utf-8"
    )
    provider = _build(monkeypatch, "codex-subscription", **{"ARENA_PROVIDER_API_KEY": str(token_file)})
    assert isinstance(provider, cls)

    # no_network devrede: auth kapısı geçildiyse tek olası hata "ağ çağrısı"
    # guard'ımızdır — yani token denetimi dürüstçe geçildi demektir.
    with pytest.raises(AssertionError, match="Ağ çağrısı yapıldı"):
        _raise_auth_error_via_complete(provider)
