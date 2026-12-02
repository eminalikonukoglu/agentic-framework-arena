"""Agentic Arena Command Line Interface (CLI) application."""

from dataclasses import dataclass
from pathlib import Path
import sys
import click
import yaml
from arena_contracts import TaskSpec

# F-17: cp1254 consoles crash on ✓/✗ glyphs (and crash again inside except blocks).
# Force UTF-8 with replacement characters for both streams, at import time.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):  # e.g. closed stream in odd embedding contexts
            pass


@click.group()
@click.version_option(version="0.1.0")
def cli() -> None:
    """Agentic Arena CLI: One task. One model. Ten frameworks. Measurable results."""
    pass


@cli.command("frameworks")
def list_frameworks() -> None:
    """List all registered agent frameworks and their status."""
    catalog_path = Path("registry/framework-catalog.yaml")
    if not catalog_path.exists():
        click.echo("Error: Framework catalog not found.")
        sys.exit(1)

    with open(catalog_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    click.echo(f"{'ID':<18} {'NAME':<24} {'RUNTIME':<12} {'PARADIGM':<28} {'STATUS'}")
    click.echo("-" * 92)
    for fw in data.get("frameworks", []):
        click.echo(
            f"{fw['id']:<18} {fw['name']:<24} {fw['runtime']:<12} {fw['paradigm']:<28} {fw['status']}"
        )


@cli.command("validate-spec")
@click.argument("spec_path", type=click.Path(exists=True))
def validate_spec(spec_path: str) -> None:
    """Validate a TaskSpec YAML file against schema and security policies."""
    with open(spec_path, encoding="utf-8") as f:
        raw_data = yaml.safe_load(f)

    try:
        spec = TaskSpec(**raw_data)
        click.echo(click.style(f"✓ TaskSpec valid for project: '{spec.project_id}'", fg="green"))
        click.echo(f"  Revision: {spec.revision}")
        click.echo(f"  Frameworks: {', '.join(spec.frameworks)}")
        click.echo(f"  Comparison mode: {spec.comparison_mode}")
    except Exception as e:
        click.echo(click.style(f"✗ TaskSpec validation failed: {e}", fg="red"))
        sys.exit(1)


# ---- F-29: the commands promised by docs/plans (F3.17/F5.10) now exist for real ----

DEFAULT_API = "http://127.0.0.1:8080"


def _request(method: str, path: str, *, json_body: dict | None = None) -> tuple[int, dict | list]:
    """Tiny stdlib HTTP client — keeps the CLI dependency-free (click/pyyaml only).

    Deployment uyumu (denetim bulgusu): API adresi ``ARENA_API_URL`` ile,
    opt-in token auth'u (``ARENA_API_TOKEN``) ise Bearer başlığıyla desteklenir;
    aksi halde token açıkken her CLI komutu 401 alırdı.
    """
    import json as _json
    import os
    import urllib.error
    import urllib.request

    base = os.environ.get("ARENA_API_URL", "").strip().rstrip("/") or DEFAULT_API
    url = f"{base}{path}"
    data = _json.dumps(json_body).encode("utf-8") if json_body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    token = os.environ.get("ARENA_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read().decode("utf-8")
            return response.status, (_json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, _json.loads(raw)
        except ValueError:
            return exc.code, {"message": raw[:200]}


def _fail(code: int, payload: dict | list) -> None:
    message = payload.get("message") if isinstance(payload, dict) else None
    detail = payload.get("detail") if isinstance(payload, dict) else None
    click.echo(click.style(f"✗ API hatası [{code}]: {message or detail or payload}", fg="red"))
    sys.exit(1)


# ---- A3: kolay kurulum — multi-provider setup sihirbazı ----
# Kaynak sözleşme: docs/plans/multi-provider-mcp-plan.md (kanonik çevre değişkeni
# sözleşmesi). Transport listesi kasıtlı olarak STATİKTİR (ARENA_KNOWN_TRANSPORTS
# gibi ortam değişkenlerinden OKUNMAZ — döngüsel bağımlılık yok). Doğrulama,
# model_gateway adaptör kodundan bağımsız, saf stdlib HTTP çağrısıdır.

VERIFY_PROMPT = "Tek kelime: OK"
VERIFY_TIMEOUT_S = 30.0
ENV_FILE_NAME = ".env"


class SetupError(Exception):
    """User-facing configuration error (Turkish message expected)."""


@dataclass(frozen=True)
class TransportSpec:
    """Static metadata for one of the 7 canonical transports."""

    id: str
    label: str
    kind: str  # "api" | "subscription" | "local"
    default_base: str
    default_model: str
    credential_path: str | None
    credential_hint: str


TRANSPORT_SPECS: tuple[TransportSpec, ...] = (
    TransportSpec(
        "chatgpt-subscription",
        "ChatGPT aboneliği (ChatGPT backend)",
        "subscription",
        "https://chatgpt.com/backend-api",
        "gpt-4.1",
        None,
        "ChatGPT oturum token'ınızı bir JSON dosyasına kaydedin ve yolunu girin "
        "(bkz. docs/providers.md).",
    ),
    TransportSpec(
        "codex-subscription",
        "Codex aboneliği (ChatGPT/Codex planı)",
        "subscription",
        "https://chatgpt.com/backend-api",
        "gpt-4.1",
        "~/.codex/auth.json",
        "Terminalde `codex login` çalıştırın; kimlik dosyası ~/.codex/auth.json "
        "altında oluşur.",
    ),
    TransportSpec(
        "openai",
        "OpenAI API (platform.openai.com)",
        "api",
        "https://api.openai.com/v1",
        "gpt-4o-mini",
        None,
        "https://platform.openai.com/api-keys adresinden anahtar alın.",
    ),
    TransportSpec(
        "anthropic",
        "Claude API (Anthropic konsolu)",
        "api",
        "https://api.anthropic.com",
        "claude-sonnet-4-5",
        None,
        "https://console.anthropic.com/settings/keys adresinden anahtar alın.",
    ),
    TransportSpec(
        "claude-subscription",
        "Claude aboneliği (Claude Code OAuth)",
        "subscription",
        "https://api.anthropic.com",
        "claude-sonnet-4-5",
        "~/.claude/.credentials.json",
        "Terminalde `claude login` çalıştırın; kimlik dosyası "
        "~/.claude/.credentials.json altında oluşur.",
    ),
    TransportSpec(
        "gemini",
        "Gemini API (Google AI Studio)",
        "api",
        "https://generativelanguage.googleapis.com",
        "gemini-2.5-pro",
        None,
        "https://aistudio.google.com/apikey adresinden anahtar alın.",
    ),
    TransportSpec(
        "opencode",
        "OpenCode yerel sunucu (ivmeX/OpenCode)",
        "local",
        "http://127.0.0.1:4096",
        "",
        None,
        "Yerel OpenCode sunucusu şifresi API anahtarı olarak kullanılır "
        "(HTTP Basic auth).",
    ),
)

TRANSPORT_IDS: tuple[str, ...] = tuple(spec.id for spec in TRANSPORT_SPECS)


def _parse_transport_choice(raw: str) -> TransportSpec | None:
    """Map menu input (1-7) or a literal transport id to its spec; None if unknown."""
    text = raw.strip()
    if text.isdigit():
        index = int(text) - 1
        if 0 <= index < len(TRANSPORT_SPECS):
            return TRANSPORT_SPECS[index]
        return None
    for spec in TRANSPORT_SPECS:
        if spec.id == text:
            return spec
    return None


def _read_env_file(path: Path) -> dict[str, str]:
    """Parse a dotenv-style file into a flat dict (comments/blank lines ignored)."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _upsert_env_line(lines: list[str], key: str, value: str) -> list[str]:
    """Replace the first `KEY=` line, drop later duplicates, or append the key."""
    import re as _re

    pattern = _re.compile(rf"^\s*{ _re.escape(key) }\s*=.*$")
    replaced = False
    out: list[str] = []
    for line in lines:
        if pattern.match(line):
            if not replaced:
                out.append(f"{key}={value}")
                replaced = True
            continue
        out.append(line)
    if not replaced:
        out.append(f"{key}={value}")
    return out


def _write_provider_env(
    path: Path,
    *,
    transport: str,
    api_key: str,
    model: str,
    base_url: str,
    opencode_user: str = "",
    opencode_provider_id: str = "",
) -> list[str]:
    """Write ARENA_PROVIDER_* AND ARENA_DESIGN_* with the same single choice.

    Existing .env style is preserved: unknown lines and comments stay untouched;
    known keys are updated in place (first occurrence), missing ones appended.
    """
    lines: list[str] = []
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()

    updates: dict[str, str] = {
        "ARENA_PROVIDER_TRANSPORT": transport,
        "ARENA_PROVIDER_API_KEY": api_key,
        # Contract name (<PREFIX>_MODEL) + legacy gateway alias (factory.py reads
        # ARENA_MODEL_ID); both are kept in sync so either reader works.
        "ARENA_PROVIDER_MODEL": model,
        "ARENA_MODEL_ID": model,
        "ARENA_DESIGN_TRANSPORT": transport,
        "ARENA_DESIGN_API_KEY": api_key,
        "ARENA_DESIGN_MODEL": model,
    }
    if base_url:
        updates["ARENA_PROVIDER_BASE_URL"] = base_url
        updates["ARENA_DESIGN_BASE_URL"] = base_url
    if opencode_user:
        updates["ARENA_PROVIDER_OPENCODE_USER"] = opencode_user
    if opencode_provider_id:
        updates["ARENA_PROVIDER_OPENCODE_PROVIDER_ID"] = opencode_provider_id

    for key, value in updates.items():
        lines = _upsert_env_line(lines, key, value)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sorted(updates)


def _first_nested(mapping: dict, *paths: tuple[str, ...]) -> str:
    """Return the first non-empty string found at any of the nested key paths."""
    for path in paths:
        node: object = mapping
        for key in path:
            if not isinstance(node, dict) or key not in node:
                node = None
                break
            node = node[key]
        if isinstance(node, str) and node.strip():
            return node.strip()
    return ""


def _token_expired(mapping: dict) -> bool:
    """Best-effort expiry check for OAuth credential files (epoch s/ms or ISO)."""
    import datetime as _dt

    raw = _first_nested(
        mapping,
        ("tokens", "expiry"),
        ("tokens", "expires_at"),
        ("claudeAiOauth", "expiresAt"),
        ("claudeAiOauth", "expires_at"),
        ("expiresAt",),
        ("expires_at",),
    )
    if not raw:
        return False  # no expiry info → let the live call report the truth
    try:
        if raw.isdigit():
            stamp = int(raw)
            if stamp > 1_000_000_000_000:  # milliseconds
                stamp /= 1000.0
            return stamp < _dt.datetime.now(_dt.timezone.utc).timestamp()
        return _dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() < (
            _dt.datetime.now(_dt.timezone.utc).timestamp()
        )
    except (ValueError, OverflowError):
        return False


def _load_subscription_token(spec: TransportSpec, credential_path: str) -> tuple[str, Path]:
    """Read the OAuth access token out of the transport's local CLI credential file.

    Expired token → net error with the fix (`codex login` / `claude login`);
    silent fallback is forbidden (plan ilkesi [4-01]).
    """
    import json as _json

    resolved = Path(credential_path).expanduser()
    if not resolved.exists():
        raise SetupError(
            f"Kimlik dosyası bulunamadı: {resolved}\n"
            f"    Çözüm: {spec.credential_hint}"
        )
    try:
        data = _json.loads(resolved.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise SetupError(f"Kimlik dosyası okunamadı ({resolved}): {exc}") from exc
    if not isinstance(data, dict):
        raise SetupError(f"Kimlik dosyası beklenmedik biçimde: {resolved}")

    token = _first_nested(
        data,
        ("tokens", "access_token"),
        ("claudeAiOauth", "accessToken"),
        ("access_token",),
        ("accessToken",),
        ("OPENAI_API_KEY",),
    )
    if not token:
        raise SetupError(
            f"Kimlik dosyasında access token bulunamadı: {resolved}\n"
            f"    Çözüm: {spec.credential_hint}"
        )
    if _token_expired(data):
        login_cmd = (
            "codex login"
            if spec.id in ("codex-subscription", "chatgpt-subscription")
            else "claude login"
        )
        raise SetupError(
            f"Token süresi dolmuş: {resolved}\n"
            f"    Çözüm: terminalde `{login_cmd}` çalıştırın."
        )
    return token, resolved


def _http_json(
    url: str,
    *,
    method: str = "POST",
    headers: dict[str, str] | None = None,
    body: dict | None = None,
    timeout_s: float = VERIFY_TIMEOUT_S,
) -> tuple[int, dict | list]:
    """Minimal stdlib JSON HTTP call (CLI stays dependency-free)."""
    import json as _json
    import urllib.error
    import urllib.request

    data = _json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        url, data=data, headers=headers or {}, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return response.status, (_json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, _json.loads(raw) if raw else {}
        except ValueError:
            return exc.code, {"message": raw[:300]}


def _verify_openai_compatible(
    base_url: str, api_key: str, model: str
) -> tuple[int, dict, str]:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": VERIFY_PROMPT}],
        "max_tokens": 16,
        "stream": False,
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    code, body = _http_json(f"{base_url.rstrip('/')}/chat/completions", headers=headers, body=payload)
    text = ""
    if isinstance(body, dict):
        choices = body.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            text = str(message.get("content") or "")
    return code, body, text


def _verify_anthropic_messages(
    base_url: str, token: str, model: str, *, oauth: bool
) -> tuple[int, dict, str]:
    headers = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    if oauth:
        headers["Authorization"] = f"Bearer {token}"
        headers["anthropic-beta"] = "oauth-2025-04-20"
    else:
        headers["x-api-key"] = token
    payload = {
        "model": model,
        "max_tokens": 16,
        "messages": [{"role": "user", "content": VERIFY_PROMPT}],
    }
    code, body = _http_json(f"{base_url.rstrip('/')}/v1/messages", headers=headers, body=payload)
    text = ""
    if isinstance(body, dict):
        blocks = body.get("content") or []
        if blocks and isinstance(blocks[0], dict):
            text = str(blocks[0].get("text") or "")
    return code, body, text


def _verify_gemini(base_url: str, api_key: str, model: str) -> tuple[int, dict, str]:
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    payload = {"contents": [{"parts": [{"text": VERIFY_PROMPT}]}]}
    url = f"{base_url.rstrip('/')}/v1beta/models/{model}:generateContent"
    code, body = _http_json(url, headers=headers, body=payload)
    text = ""
    if isinstance(body, dict):
        candidates = body.get("candidates") or []
        if candidates and isinstance(candidates[0], dict):
            content = candidates[0].get("content") or {}
            parts = content.get("parts") or []
            if parts and isinstance(parts[0], dict):
                text = str(parts[0].get("text") or "")
    return code, body, text


def _verify_codex_responses(
    base_url: str, token: str, model: str
) -> tuple[int, dict, str]:
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    payload = {
        "model": model,
        "input": [
            {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": VERIFY_PROMPT}],
            }
        ],
        "store": False,
        "stream": False,
    }
    code, body = _http_json(f"{base_url.rstrip('/')}/codex/responses", headers=headers, body=payload)
    text = ""
    if isinstance(body, dict):
        text = str(body.get("output_text") or "")
        if not text:
            for item in body.get("output") or []:
                if not isinstance(item, dict):
                    continue
                for block in item.get("content") or []:
                    if isinstance(block, dict) and block.get("text"):
                        text = str(block["text"])
                        break
                if text:
                    break
    return code, body, text


def _verify_opencode(
    base_url: str,
    password: str,
    model: str,
    opencode_user: str,
    opencode_provider_id: str,
) -> tuple[int, dict, str]:
    import base64 as _b64

    user = opencode_user or "opencode"
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Basic " + _b64.b64encode(f"{user}:{password}".encode()).decode(),
    }
    payload: dict = {"prompt": VERIFY_PROMPT}
    if model:
        # factory.py defaults provider_id to model_id when no explicit override
        # is configured; mirror that so the model ref is always forwarded.
        payload["model"] = {"id": model, "providerID": opencode_provider_id or model}
    code, body = _http_json(
        f"{base_url.rstrip('/')}/api/experimental/generate/text",
        headers=headers,
        body=payload,
    )
    text = ""
    if isinstance(body, dict):
        data = body.get("data")
        inner = data if isinstance(data, dict) else body
        text = str(inner.get("text") or inner.get("response") or body.get("text") or "")
    return code, body, text


def _verify_provider(
    transport: str,
    api_key: str,
    model: str,
    base_url: str,
    *,
    opencode_user: str = "",
    opencode_provider_id: str = "",
) -> tuple[str, str]:
    """One minimal live call against the chosen transport.

    Returns (status, detail) with status ∈ {OK, KIMLIK_HATASI, LINK_HATASI}.
    Standalone stdlib implementation — model_gateway adaptör kodundan bağımsız.
    """
    spec = next((s for s in TRANSPORT_SPECS if s.id == transport), None)
    if spec is None:
        return "KIMLIK_HATASI", f"Bilinmeyen transport: {transport}"

    token_for_call = api_key
    if spec.kind == "subscription":
        try:
            token_for_call, _resolved = _load_subscription_token(spec, api_key)
        except SetupError as exc:
            return "KIMLIK_HATASI", str(exc)

    try:
        if transport == "openai":
            code, body, text = _verify_openai_compatible(base_url, token_for_call, model)
        elif transport in ("anthropic", "claude-subscription"):
            code, body, text = _verify_anthropic_messages(
                base_url, token_for_call, model, oauth=(transport == "claude-subscription")
            )
        elif transport == "gemini":
            code, body, text = _verify_gemini(base_url, token_for_call, model)
        elif transport in ("codex-subscription", "chatgpt-subscription"):
            code, body, text = _verify_codex_responses(base_url, token_for_call, model)
        elif transport == "opencode":
            code, body, text = _verify_opencode(
                base_url, token_for_call, model, opencode_user, opencode_provider_id
            )
        else:  # pragma: no cover — TRANSPORT_SPECS exhaustive
            return "KIMLIK_HATASI", f"Desteklenmeyen transport: {transport}"
    except SetupError as exc:
        return "KIMLIK_HATASI", str(exc)
    except TimeoutError:
        return "LINK_HATASI", f"İstek {VERIFY_TIMEOUT_S:.0f} sn içinde yanıtlanmadı."
    except OSError as exc:  # urllib.error.URLError, socket errors, vb.
        return "LINK_HATASI", f"Uç noktaya erişilemedi: {exc}"

    if code in (401, 403):
        message = body.get("message") or body.get("error") if isinstance(body, dict) else body
        login_hint = (
            f" Çözüm: {spec.credential_hint}" if spec.kind == "subscription" else ""
        )
        return "KIMLIK_HATASI", f"HTTP {code}: kimlik reddedildi ({message}).{login_hint}"
    if 200 <= code < 300 and text.strip():
        return "OK", f'yanıt: "{text.strip()[:60]}"'
    if 200 <= code < 300:
        return "LINK_HATASI", f"HTTP {code} ama beklenen metin yanıtında yok."
    message = body.get("message") or body.get("error") if isinstance(body, dict) else body
    return "LINK_HATASI", f"HTTP {code}: {str(message)[:200]}"


def _prompt_transport() -> TransportSpec:
    click.echo("\nSağlayıcı seçin (transport):")
    for index, spec in enumerate(TRANSPORT_SPECS, start=1):
        kind_label = {"api": "API anahtarı", "subscription": "abonelik (OAuth)", "local": "yerel sunucu"}[spec.kind]
        click.echo(f"  {index}) {spec.label:<46} [{kind_label}]")
    while True:
        raw = click.prompt("Seçim (1-7 veya transport adı)")
        spec = _parse_transport_choice(raw)
        if spec is not None:
            return spec
        click.echo(click.style("✗ Geçersiz seçim — 1-7 arası bir numara girin.", fg="red"))


def _prompt_api_key(spec: TransportSpec) -> str:
    while True:
        value = click.prompt(
            f"{spec.label} için API anahtarı / kimlik yolu", hide_input=True
        ).strip()
        if value:
            return value
        click.echo(click.style("✗ Boş olamaz.", fg="red"))


def _prompt_credential_path(spec: TransportSpec) -> str:
    default = spec.credential_path or ""
    while True:
        value = click.prompt(
            "Kimlik dosyası yolu", default=default, show_default=bool(default)
        ).strip()
        expanded = Path(value or default).expanduser()
        if expanded.exists():
            return str(value or default)
        click.echo(
            click.style(
                f"✗ Dosya bulunamadı: {expanded}\n"
                f"    Çözüm: {spec.credential_hint}",
                fg="red",
            )
        )


def _collect_configuration(
    spec: TransportSpec,
    *,
    api_key: str | None,
    model: str | None,
    base_url: str | None,
    interactive: bool,
) -> dict[str, str]:
    """Resolve key/model/base-url for the transport (prompts when interactive)."""
    resolved_base = base_url or spec.default_base
    resolved_model = model if model is not None else spec.default_model
    config: dict[str, str] = {
        "transport": spec.id,
        "base_url": resolved_base,
        "model": resolved_model,
        "api_key": "",
        "opencode_user": "",
        "opencode_provider_id": "",
    }

    if spec.kind == "subscription":
        if api_key:
            config["api_key"] = api_key
        elif spec.credential_path:
            # Default credential file path is used as ARENA_PROVIDER_API_KEY (sözleşme:
            # abonelik transportlarında API_KEY = token dosyasının YOLU).
            config["api_key"] = spec.credential_path
            if interactive:
                config["api_key"] = _prompt_credential_path(spec)
        elif interactive:
            config["api_key"] = _prompt_api_key(spec)
        else:
            raise SetupError(
                f"{spec.id} için --api-key (kimlik dosyası yolu) gerekli.\n"
                f"    Çözüm: {spec.credential_hint}"
            )
    elif spec.kind in ("api", "local"):
        if api_key:
            config["api_key"] = api_key
        elif interactive:
            label = "OpenCode sunucu şifresi" if spec.kind == "local" else "API anahtarı"
            while True:
                value = click.prompt(label, hide_input=True).strip()
                if value:
                    config["api_key"] = value
                    break
                click.echo(click.style("✗ Boş olamaz.", fg="red"))
        else:
            raise SetupError(f"{spec.id} için --api-key gerekli.")

    if interactive and spec.kind == "local":
        config["opencode_user"] = (
            click.prompt("OpenCode kullanıcı adı", default="opencode", show_default=True).strip()
            or "opencode"
        )
        config["opencode_provider_id"] = click.prompt(
            "OpenCode provider ID (boş = sunucu varsayılanı)", default="", show_default=False
        ).strip()
    if interactive:
        config["model"] = click.prompt(
            "Model kimliği", default=config["model"] or "(sunucu varsayılanı)",
            show_default=True,
        ).strip()
        if config["model"] == "(sunucu varsayılanı)":
            config["model"] = ""
        config["base_url"] = click.prompt(
            "Uç nokta (BASE_URL)", default=spec.default_base, show_default=True
        ).strip()
    return config


def _echo_verification(status: str, detail: str) -> None:
    color = {"OK": "green"}.get(status, "red")
    click.echo(click.style(f"{status}: {detail}", fg=color))


@cli.command("setup")
@click.option("--transport", type=click.Choice(TRANSPORT_IDS), default=None, help="Sağlayıcı transport'u (verilmezse interaktif menü)")
@click.option("--api-key", default=None, help="API anahtarı VEYA abonelik transportlarında kimlik dosyası yolu")
@click.option("--model", default=None, help="Model kimliği (ör. gpt-4o-mini)")
@click.option("--base-url", default=None, help="Uç nokta override (varsayılan transporta göre)")
@click.option("--check", "check_only", is_flag=True, default=False, help=".env'deki mevcut yapılandırmayı etkileşimsiz yeniden doğrula")
def setup(
    transport: str | None,
    api_key: str | None,
    model: str | None,
    base_url: str | None,
    check_only: bool,
) -> None:
    """Choose a provider, write .env (ARENA_PROVIDER_* + ARENA_DESIGN_*), verify live."""
    env_path = Path.cwd() / ENV_FILE_NAME

    if check_only:
        values = _read_env_file(env_path)
        current = values.get("ARENA_PROVIDER_TRANSPORT", "")
        key = values.get("ARENA_PROVIDER_API_KEY", "")
        if not current or not key:
            click.echo(click.style("KIMLIK_HATASI: .env'de ARENA_PROVIDER_TRANSPORT / ARENA_PROVIDER_API_KEY eksik. Çözüm: arena setup", fg="red"))
            sys.exit(1)
        current_model = values.get("ARENA_PROVIDER_MODEL") or values.get("ARENA_MODEL_ID", "")
        current_spec = next((s for s in TRANSPORT_SPECS if s.id == current), None)
        current_base = values.get("ARENA_PROVIDER_BASE_URL", "") or (
            current_spec.default_base if current_spec else ""
        )
        if not current_base:
            click.echo(click.style(f"KIMLIK_HATASI: {current} için BASE_URL belirlenemedi. Çözüm: arena setup", fg="red"))
            sys.exit(1)
        click.echo(f".env doğrulanıyor (transport={current}, model={current_model or '—'})...")
        status, detail = _verify_provider(current, key, current_model, current_base)
        _echo_verification(status, detail)
        sys.exit(0 if status == "OK" else 1)

    if transport:
        spec = next((s for s in TRANSPORT_SPECS if s.id == transport), None)
        assert spec is not None  # click.Choice guarantees this
    else:
        spec = _prompt_transport()

    try:
        config = _collect_configuration(
            spec, api_key=api_key, model=model, base_url=base_url, interactive=transport is None
        )
    except SetupError as exc:
        click.echo(click.style(f"✗ {exc}", fg="red"))
        sys.exit(1)

    written = _write_provider_env(
        env_path,
        transport=config["transport"],
        api_key=config["api_key"],
        model=config["model"],
        base_url=config["base_url"],
        opencode_user=config["opencode_user"],
        opencode_provider_id=config["opencode_provider_id"],
    )
    click.echo(
        click.style(
            f"✓ .env güncellendi ({', '.join(written)}); anahtar konsola yansıtılmaz.",
            fg="green",
        )
    )

    click.echo(f"Canlı doğrulama ({spec.id}, {VERIFY_TIMEOUT_S:.0f} sn zaman aşımı)...")
    status, detail = _verify_provider(
        config["transport"],
        config["api_key"],
        config["model"],
        config["base_url"],
        opencode_user=config["opencode_user"],
        opencode_provider_id=config["opencode_provider_id"],
    )
    _echo_verification(status, detail)
    if status != "OK":
        click.echo("Not: .env yazıldı; sorunu çözüp `arena setup --check` ile yeniden doğrulayın.")
        sys.exit(1)
    click.echo("Hazır! Sistemi başlatmak için: run_system.bat (veya: python -m uvicorn ...)")


# ---- A3: arena doctor — kompakt sağlık tablosu ----

DEFAULT_WEB = "http://127.0.0.1:3000"


def _http_probe(url: str, *, timeout_s: float = 5.0) -> tuple[bool, str]:
    """Cheap reachability probe: ANY HTTP status counts as reachable."""
    import urllib.request

    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return True, f"HTTP {response.status}"
    except OSError as exc:
        import urllib.error

        if isinstance(exc, urllib.error.HTTPError):
            return True, f"HTTP {exc.code}"
        return False, str(exc)[:120]


@cli.command("doctor")
def doctor() -> None:
    """Compact OK/FAIL health table: .env, API, web, LLM endpoint, framework skeletons."""
    rows: list[tuple[str, str, str]] = []  # (bileşen, durum, not)

    # 1) .env presence + validity
    env_path = Path.cwd() / ENV_FILE_NAME
    values = _read_env_file(env_path)
    if not env_path.exists():
        rows.append((".env", "FAIL", "dosya yok — `arena setup` çalıştırın"))
    elif not values.get("ARENA_PROVIDER_TRANSPORT"):
        rows.append((".env", "FAIL", "ARENA_PROVIDER_TRANSPORT eksik — `arena setup` çalıştırın"))
    elif values.get("ARENA_PROVIDER_TRANSPORT") not in TRANSPORT_IDS:
        rows.append((".env", "FAIL", f"bilinmeyen transport: {values['ARENA_PROVIDER_TRANSPORT']}"))
    elif not values.get("ARENA_PROVIDER_API_KEY"):
        rows.append((".env", "UYARI", "anahtar boş — benchmark'lar mock modelde çalışır"))
    else:
        rows.append((
            ".env",
            "OK",
            f"transport={values['ARENA_PROVIDER_TRANSPORT']} "
            f"model={values.get('ARENA_PROVIDER_MODEL') or values.get('ARENA_MODEL_ID') or '—'}",
        ))

    # 2) API /healthz (+ /readyz when reachable)
    api_base = (values.get("ARENA_API_URL", "").strip().rstrip("/") or DEFAULT_API)
    ok, detail = _http_probe(f"{api_base}/healthz")
    if ok:
        rows.append(("API /healthz", "OK", f"{api_base} ({detail})"))
        import json as _json
        import urllib.request as _ureq

        try:
            with _ureq.urlopen(f"{api_base}/readyz", timeout=5.0) as response:
                ready = _json.loads(response.read().decode("utf-8"))
            persist = ready.get("persist_healthy")
            rows.append((
                "API /readyz",
                "OK" if persist else "FAIL",
                f"persist={persist} fixture={ready.get('fixture_verified')}",
            ))
        except (OSError, ValueError):
            rows.append(("API /readyz", "FAIL", "readyz yanıtlanmadı"))
    else:
        rows.append(("API /healthz", "FAIL", f"{api_base} erişilemedi (API kapalı olabilir)"))
        rows.append(("API /readyz", "FAIL", "API kapalı"))

    # 3) Web UI port 3000
    ok, detail = _http_probe(DEFAULT_WEB)
    rows.append(("Web UI (:3000)", "OK" if ok else "FAIL", detail))

    # 4) LLM endpoint reachability / subscription credential file
    transport = values.get("ARENA_PROVIDER_TRANSPORT", "")
    spec = next((s for s in TRANSPORT_SPECS if s.id == transport), None)
    provider_key = values.get("ARENA_PROVIDER_API_KEY", "")
    if spec is None:
        if transport:  # unknown transport already reported by the .env row
            rows.append(("LLM uç noktası", "FAIL", "transport tanınmıyor"))
        else:
            rows.append(("LLM uç noktası", "UYARI", "yapılandırma yok (mock modu)"))
    elif spec.kind == "subscription":
        cred = Path(provider_key).expanduser() if provider_key else None
        if cred and cred.exists():
            rows.append(("LLM uç noktası", "OK", f"kimlik dosyası var: {cred}"))
        else:
            rows.append((
                "LLM uç noktası",
                "FAIL",
                f"kimlik dosyası yok: {cred or spec.credential_path} — {spec.credential_hint}",
            ))
    else:
        ok, detail = _http_probe(spec.default_base, timeout_s=8.0)
        if ok:
            rows.append(("LLM uç noktası", "OK", f"{spec.default_base} erişilebilir ({detail})"))
        else:
            rows.append(("LLM uç noktası", "FAIL", f"{spec.default_base} erişilemedi ({detail})"))

    # 5) Framework skeletons (runtimes/*/manifest.yaml)
    manifests = sorted(Path("runtimes").glob("*/manifest.yaml"))
    rows.append((
        "Framework iskeletleri",
        "OK" if manifests else "FAIL",
        f"{len(manifests)} manifest (runtimes/*/manifest.yaml)",
    ))

    # Print the compact table
    click.echo("")
    click.echo(f"{'BİLEŞEN':<24} {'DURUM':<7} NOT")
    click.echo("-" * 100)
    failed = False
    for component, status, detail in rows:
        failed = failed or status == "FAIL"
        color = {"OK": "green", "FAIL": "red"}.get(status, "yellow")
        padded = status.ljust(7)
        styled = click.style(padded, fg=color)
        click.echo(f"{component:<24} {styled} {detail}")
    click.echo("")
    if failed:
        click.echo(click.style("✗ Sorunlar var — yukarıdaki FAIL satırlarına bakın.", fg="red"))
        sys.exit(1)
    click.echo(click.style("✓ Tüm bileşenler sağlıklı.", fg="green"))


@cli.group("experiment")
def experiment() -> None:
    """Create, build, run and inspect experiments through the API."""


@experiment.command("create")
@click.option("--spec", "spec_path", required=True, type=click.Path(exists=True), help="TaskSpec YAML dosyası")
@click.option("--approve", is_flag=True, default=False, help="Şartnameyi açıkça onayla (otomatik onay yoktur)")
def experiment_create(spec_path: str, approve: bool) -> None:
    """Create a project + spec (+ optionally an approved experiment) from a TaskSpec YAML."""
    with open(spec_path, encoding="utf-8") as f:
        spec = TaskSpec(**yaml.safe_load(f))

    task_data = dict(spec.task)
    task_data.setdefault("frameworks", spec.frameworks)

    code, project = _request("POST", "/v1/projects", json_body={"name": spec.project_id})
    if code != 201:
        _fail(code, project if isinstance(project, dict) else {})
    click.echo(f"Proje: {project['id']}")

    code, created_spec = _request("POST", f"/v1/projects/{project['id']}/specs", json_body={"task_data": task_data})
    if code != 201:
        _fail(code, created_spec if isinstance(created_spec, dict) else {})
    click.echo(f"Şartname: {created_spec['id']} (hash {created_spec['spec_hash'][:12]}…)")

    if not approve:
        click.echo("Onay bekleniyor (--approve ile şartnameyi açıkça onaylayın).")
        return

    code, approved = _request(
        "POST", f"/v1/specs/{created_spec['id']}/approve?expected_hash={created_spec['spec_hash']}"
    )
    if code != 200:
        _fail(code, approved if isinstance(approved, dict) else {})

    code, exp = _request("POST", "/v1/experiments", json_body={"spec_id": created_spec["id"]})
    if code != 201:
        _fail(code, exp if isinstance(exp, dict) else {})
    click.echo(f"Deney: {exp['id']} (durum: {exp['status']})")


@experiment.command("build")
@click.argument("experiment_id")
def experiment_build(experiment_id: str) -> None:
    """Build the worker bundles for an experiment (202 Accepted)."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/build")
    if code != 202:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style(f"✓ Build kuyruğa alındı ({experiment_id})", fg="green"))


@experiment.command("run")
@click.argument("experiment_id")
def experiment_run(experiment_id: str) -> None:
    """Start (or resume) an experiment run (202 Accepted)."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/run")
    if code != 202:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style(f"✓ Koşu başlatıldı ({experiment_id})", fg="green"))
    click.echo("Durum: arena experiment status " + experiment_id)


@experiment.command("status")
@click.argument("experiment_id")
def experiment_status(experiment_id: str) -> None:
    """Print the experiment's live status and per-framework progress."""
    code, body = _request("GET", f"/v1/experiments/{experiment_id}")
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(f"Durum: {body['status']}  (model: {body.get('model_snapshot', '—')})")
    for cand in body.get("candidate_details", []):
        click.echo(
            f"  {cand['framework_id']:<18} {cand['status']:<10} "
            f"rep {cand['progress']['repetitions_done']}/{cand['progress']['repetitions_total']}"
        )
    if body.get("error"):
        click.echo(click.style(f"  Hata: {body['error']}", fg="red"))


@experiment.command("report")
@click.argument("experiment_id")
def experiment_report(experiment_id: str) -> None:
    """Compute and print the weighted ranking for a finished experiment."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/rankings", json_body={})
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(f"Sıralama durumu: {body.get('status')}")
    if body.get("message"):
        click.echo(f"  {body['message']}")
    for i, row in enumerate(body.get("ranked", []), start=1):
        click.echo(
            f"  {i}. {row['framework_id']:<18} puan={row['total_score']:.2f} "
            f"(kalite {row['breakdown']['quality']:.1f}, hız {row['breakdown']['speed']:.1f}, "
            f"token {row['breakdown']['token']:.1f}, güvenilirlik {row['breakdown']['reliability']:.1f})"
        )
    if body.get("ineligible"):
        click.echo(f"  Elenanlar: {', '.join(body['ineligible'])}")


@cli.command("export")
@click.argument("candidate_id")
@click.option("--format", "fmt", default="zip", type=click.Choice(["zip", "docker", "poetry"]), show_default=True)
def export_candidate(candidate_id: str, fmt: str) -> None:
    """Export a candidate's standalone project bundle (zip/docker/poetry)."""
    code, body = _request("POST", f"/v1/candidates/{candidate_id}/exports?format={fmt}")
    if code != 201:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style("✓ Dışa aktarıldı", fg="green"))
    click.echo(f"  Dosya: {body['filename']} ({body['size_bytes']} bayt)")
    click.echo(f"  SHA256: {body['sha256']}")
    click.echo(f"  Secret taraması: {body['secrets_found']} bulgu")


if __name__ == "__main__":
    cli()
