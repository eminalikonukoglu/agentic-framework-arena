"""``container_executor`` birim testleri — docker GEREKTİRMEZ.

İzolasyon argv'si saf fonksiyonla üretilir; backend yönlendirmesi
``ARENA_SDK_BACKEND`` üzerinden dürüstçe çalışır. Gerçek konteyner koşumu
``tests/oci`` altında ayrı (dürüst skip'li) testlerde yapılır.
"""

from __future__ import annotations

import pytest
from arena_api import container_executor, sdk_executor


def test_build_container_command_has_full_isolation() -> None:
    cmd = container_executor.build_container_command(
        "C:/tools/docker.exe", "arena-worker-langgraph:local"
    )
    assert cmd[0] == "C:/tools/docker.exe"
    assert cmd[1:3] == ["run", "--rm"]
    assert "-i" in cmd
    # ADR-0004 izolasyon bayrakları — eksikliği izolasyon iddiası olurdu.
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--tmpfs" in cmd
    tmpfs_value = cmd[cmd.index("--tmpfs") + 1]  # noqa: S108 — docker tmpfs bayrağı
    assert tmpfs_value == "/tmp:size=64m"  # noqa: S108 — docker tmpfs bayrağı
    assert "--user" in cmd and "65534:65534" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--security-opt" in cmd and "no-new-privileges" in cmd
    # İmaj argv'nin SONUNCUSUDUR (docker run imajdan sonraki argümanı komut sayar).
    assert cmd[-1] == "arena-worker-langgraph:local"
    # Konteyner içinde kalıcı ledger ve sağlayıcı anahtarı sıfırlanır.
    ledger_idx = cmd.index("--env")
    assert cmd[ledger_idx + 1] == "ARENA_USAGE_LEDGER="
    assert "ARENA_PROVIDER_API_KEY=" in cmd


def test_selected_backend_defaults_and_honest_invalid() -> None:
    # 2026-12-03 kararı: varsayılan OCI (dürüst venv fallback'i mekanizması
    # sayesinde güvenli — bkz. container_executor.DEFAULT_BACKEND docstring).
    assert container_executor.selected_backend() == "oci"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv(container_executor.BACKEND_ENV, "venv")
        assert container_executor.selected_backend() == "venv"
        mp.setenv(container_executor.BACKEND_ENV, "bogus-mod")
        # Bilinmeyen değer SAHTE YOL AÇMAZ — dürüst varsayılana (oci) döner;
        # ortam yoksa koşum katmanı venv'e dürüst gerekçeyle düşer.
        assert container_executor.selected_backend() == "oci"


def test_environment_ready_gives_honest_reasons(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(container_executor, "docker_exe", lambda: None)
    reason = container_executor.environment_ready("langgraph")
    assert reason is not None and "docker" in reason

    fake = "C:/nonexistent/docker.exe"
    monkeypatch.setattr(container_executor, "docker_exe", lambda: fake)
    reason = container_executor.environment_ready("langgraph")
    assert reason is not None and "daemon" in reason

    monkeypatch.setattr(container_executor, "docker_available", lambda docker=None: True)
    reason = container_executor.environment_ready("unknown-framework")
    assert reason is not None and "tanımlı değil" in reason

    reason = container_executor.environment_ready("langgraph")
    assert reason is not None and "arena-worker-langgraph:local" in reason and "yok" in reason


def test_oci_backend_routes_to_container_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = {"status": "done", "result": {"execution_mode": "sdk-oci"}}
    calls: list[str] = []

    def fake_run(**kwargs):
        calls.append(kwargs["framework_id"])
        return sentinel

    monkeypatch.setenv(container_executor.BACKEND_ENV, "oci")
    monkeypatch.setattr(container_executor, "run_container_repetition", fake_run)
    outcome = sdk_executor.run_sdk_repetition(
        framework_id="langgraph",
        run_id="r1",
        experiment_id="e1",
        candidate_id="c1",
        repetition=1,
        input_ref="benchmarks/fixtures/doc-review/public/sample1.txt",
    )
    assert outcome is sentinel
    assert calls == ["langgraph"]


def test_oci_fallback_is_honest_not_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_unavailable(**kwargs):
        return {"status": "unavailable", "reason": "izole imaj yerelde yok"}

    monkeypatch.setenv(container_executor.BACKEND_ENV, "oci")
    monkeypatch.setattr(container_executor, "run_container_repetition", fake_unavailable)
    monkeypatch.setattr(sdk_executor, "probe", lambda framework_id=None: None)
    outcome = sdk_executor.run_sdk_repetition(
        framework_id="langgraph",
        run_id="r2",
        experiment_id="e2",
        candidate_id="c2",
        repetition=1,
        input_ref="benchmarks/fixtures/doc-review/public/sample1.txt",
    )
    assert outcome["status"] == "unavailable"
    # Dürüstlük: OCI istendi ama yapılamadı notu kayıp değil.
    assert "OCI istendi ancak kullanılamadı" in outcome["reason"]
    assert "SDK ortamı hazır değil" in outcome["reason"]


def test_default_backend_attempts_container_and_falls_back_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """2026-12-03: varsayılan backend OCI'dır; container yolu DENER, düşerse dürüst.

    Varsayılanla koşum container_executor'a GİDER (env set edilmemişken bile);
    imaj yoksa dönen not venv'e düşüşü dürüstçe açıklar ve sonuç asla sahte
    "sdk-oci" taşımaz.
    """
    container_calls: list[str] = []

    def spy(**kwargs):
        container_calls.append(str(kwargs.get("framework_id")))
        return {"status": "unavailable", "reason": "spy"}

    monkeypatch.delenv(container_executor.BACKEND_ENV, raising=False)
    monkeypatch.setattr(container_executor, "run_container_repetition", spy)
    monkeypatch.setattr(sdk_executor, "probe", lambda framework_id=None: None)
    outcome = sdk_executor.run_sdk_repetition(
        framework_id="langgraph",
        run_id="r3",
        experiment_id="e3",
        candidate_id="c3",
        repetition=1,
        input_ref="benchmarks/fixtures/doc-review/public/sample1.txt",
    )
    # Varsayılan OCI: container yolu denendi (spy çağrıldı)...
    assert container_calls == ["langgraph"]
    # ...ve kullanılamadığında sonuç DÜRÜST unavailable (sahte sdk-oci yok).
    assert outcome["status"] == "unavailable"
    assert "spy" in outcome["reason"]


def test_images_cover_supported_frameworks() -> None:
    for framework in sdk_executor._SUPPORTED_FRAMEWORKS:
        assert container_executor.image_for(framework), framework
