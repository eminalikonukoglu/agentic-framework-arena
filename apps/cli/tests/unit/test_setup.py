"""Unit tests for the setup wizard: .env writer, menu parsing, doctor surface.

No network access: the live verifier is monkeypatched in every test.
"""

import json

from click.testing import CliRunner

from arena_cli import main
from arena_cli.main import (
    _parse_transport_choice,
    _read_env_file,
    _upsert_env_line,
    _write_provider_env,
    cli,
)


# ---- .env writer -----------------------------------------------------------


def test_upsert_env_line_replaces_first_drops_duplicates_appends() -> None:
    lines = ["# comment", "ARENA_PROVIDER_TRANSPORT=openai", "ARENA_MODEL_ID=x"]
    out = _upsert_env_line(lines, "ARENA_PROVIDER_TRANSPORT", "anthropic")
    assert "# comment" in out
    assert "ARENA_PROVIDER_TRANSPORT=anthropic" in out
    assert sum(1 for line in out if line.startswith("ARENA_PROVIDER_TRANSPORT=")) == 1

    out = _upsert_env_line(["A=1", "A=2"], "A", "3")
    assert out == ["A=3"]

    out = _upsert_env_line([], "NEW_KEY", "v")
    assert out == ["NEW_KEY=v"]


def test_write_provider_env_preserves_style_sets_both_prefixes(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("# header comment\nARENA_ENV=development\n", encoding="utf-8")

    written = _write_provider_env(
        env,
        transport="gemini",
        api_key="AIza-test-secret",
        model="gemini-2.5-pro",
        base_url="",
    )
    text = env.read_text(encoding="utf-8")
    lines = text.splitlines()

    # Existing style preserved (header comment + unrelated key untouched).
    assert "# header comment" in lines
    assert "ARENA_ENV=development" in lines

    # Both prefixes get the same single choice + legacy alias.
    for key in ("ARENA_PROVIDER_TRANSPORT", "ARENA_DESIGN_TRANSPORT"):
        assert f"{key}=gemini" in text
    for key in (
        "ARENA_PROVIDER_API_KEY",
        "ARENA_DESIGN_API_KEY",
        "ARENA_PROVIDER_MODEL",
        "ARENA_MODEL_ID",
        "ARENA_DESIGN_MODEL",
    ):
        expected = "gemini-2.5-pro" if "MODEL" in key else "AIza-test-secret"
        assert f"{key}={expected}" in text
    # No BASE_URL line when no override was given.
    assert "ARENA_PROVIDER_BASE_URL=" not in text
    assert {"ARENA_PROVIDER_TRANSPORT", "ARENA_DESIGN_API_KEY"} <= set(written)


# ---- menu parsing ----------------------------------------------------------


def test_parse_transport_choice_indices_and_ids() -> None:
    assert _parse_transport_choice("1").id == "chatgpt-subscription"
    assert _parse_transport_choice("2").id == "codex-subscription"
    assert _parse_transport_choice("3").id == "openai"
    assert _parse_transport_choice("4").id == "anthropic"
    assert _parse_transport_choice("5").id == "claude-subscription"
    assert _parse_transport_choice("6").id == "gemini"
    assert _parse_transport_choice("7").id == "opencode"
    assert _parse_transport_choice(" openai ").id == "openai"
    assert _parse_transport_choice("0") is None
    assert _parse_transport_choice("8") is None
    assert _parse_transport_choice("bogus") is None


# ---- setup command (verification monkeypatched — no network) ---------------


def _fake_verify_ok(monkeypatch) -> dict:
    calls: dict = {}

    def fake_verify(transport, api_key, model, base_url, **kwargs):
        calls["args"] = (transport, api_key, model, base_url)
        return "OK", 'yanıt: "OK"'

    monkeypatch.setattr(main, "_verify_provider", fake_verify)
    return calls


def test_setup_non_interactive_writes_env_and_never_echoes_key(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    calls = _fake_verify_ok(monkeypatch)
    runner = CliRunner()

    result = runner.invoke(
        cli,
        ["setup", "--transport", "openai", "--api-key", "sk-test-123", "--model", "gpt-4o-mini"],
    )

    assert result.exit_code == 0, result.output
    assert "sk-test-123" not in result.output  # key is never printed back
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "ARENA_PROVIDER_TRANSPORT=openai" in text
    assert "ARENA_PROVIDER_API_KEY=sk-test-123" in text
    assert "ARENA_DESIGN_TRANSPORT=openai" in text
    assert calls["args"] == ("openai", "sk-test-123", "gpt-4o-mini", "https://api.openai.com/v1")


def test_setup_interactive_menu_with_simulated_input(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls = _fake_verify_ok(monkeypatch)
    runner = CliRunner()
    # 3 = openai in the menu; then hidden key; model default (Enter); base default (Enter).
    result = runner.invoke(cli, ["setup"], input="3\nsk-sim-456\n\n\n")

    assert result.exit_code == 0, result.output
    assert "sk-sim-456" not in result.output
    assert "Sağlayıcı seçin" in result.output
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    values = _read_env_file(tmp_path / ".env")
    assert values["ARENA_PROVIDER_TRANSPORT"] == "openai"
    assert values["ARENA_PROVIDER_MODEL"] == "gpt-4o-mini"  # transport default accepted
    assert "ARENA_DESIGN_API_KEY=sk-sim-456" in text
    assert calls["args"][0] == "openai"


def test_setup_subscription_takes_credential_file_path(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls = _fake_verify_ok(monkeypatch)
    credential = tmp_path / "auth.json"
    credential.write_text(
        json.dumps({"tokens": {"access_token": "tok", "expiry": "9999-01-01T00:00:00Z"}}),
        encoding="utf-8",
    )
    runner = CliRunner()

    result = runner.invoke(
        cli,
        [
            "setup",
            "--transport",
            "codex-subscription",
            "--api-key",
            str(credential),
        ],
    )

    assert result.exit_code == 0, result.output
    values = _read_env_file(tmp_path / ".env")
    assert values["ARENA_PROVIDER_API_KEY"] == str(credential)
    assert values["ARENA_PROVIDER_TRANSPORT"] == "codex-subscription"
    assert calls["args"][0] == "codex-subscription"


def test_setup_non_interactive_subscription_without_key_fails_loudly(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _fake_verify_ok(monkeypatch)
    runner = CliRunner()

    result = runner.invoke(cli, ["setup", "--transport", "chatgpt-subscription"])

    assert result.exit_code == 1
    assert "--api-key" in result.output


def test_setup_check_without_env_reports_kimlik_hatasi(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    result = runner.invoke(cli, ["setup", "--check"])

    assert result.exit_code == 1
    assert "KIMLIK_HATASI" in result.output


def test_setup_check_rereads_current_env(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls = _fake_verify_ok(monkeypatch)
    _write_provider_env(
        tmp_path / ".env",
        transport="opencode",
        api_key="pw",
        model="genel",
        base_url="http://127.0.0.1:4096",
        opencode_provider_id="genel",
    )
    runner = CliRunner()

    result = runner.invoke(cli, ["setup", "--check"])

    assert result.exit_code == 0, result.output
    assert calls["args"] == ("opencode", "pw", "genel", "http://127.0.0.1:4096")


# ---- doctor ----------------------------------------------------------------


def test_doctor_graceful_without_env_or_services(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    result = runner.invoke(cli, ["doctor"])

    # Graceful: never crashes; FAIL rows yield exit code 1 but a full table.
    assert result.exit_code in (0, 1)
    assert "BİLEŞEN" in result.output
    assert ".env" in result.output
    assert "Framework iskeletleri" in result.output


def test_verify_unknown_transport_reports_kimlik_hatasi() -> None:
    # Pure error path guard — no network involved.
    status, detail = main._verify_provider("not-a-transport", "k", "m", "http://127.0.0.1:9")
    assert status == "KIMLIK_HATASI"
    assert "not-a-transport" in detail
