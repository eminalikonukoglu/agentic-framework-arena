"""ADR-0004: SBOM/manifest kayıtlarının doğrulanması.

``scripts/record_image_sbom.py`` imaj İÇİNDE koşan paket envanterini
kaydeder (Python imajları ``pip list``, mastra Node imajı ``npm ls --depth=0
--json``); bu test kaydın DÜRÜST ve GÜNCEL olduğunu doğrular:

- kayıt varsa ``image_id`` canlı ``docker image inspect`` ile aynıdır,
- ``pinned_match`` True'dur (pinli SDK imajda gerçekten kurulu),
- envanterde pinli SDK'nın sürümü beklentiyle birebir aynıdır.

Dürüst önkoşullar: docker/imaj yoksa ya da kayıt henüz üretilmediyse SKIP —
sahte kayıt üretilmez/varsayılmaz.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.record_image_sbom import TARGETS, docker_path, image_identity  # noqa: E402

_ARTIFACTS = REPO_ROOT / "artifacts" / "oci"


def _skip_reason() -> str | None:
    docker = docker_path()
    if docker is None:
        return "docker CLI bulunamadı"
    missing_all = all(
        image_identity(docker, image) is None for _, image, _, _ in TARGETS
    )
    if missing_all:
        return "imajların hiçbiri yerelde yok"
    return None


pytestmark = pytest.mark.skipif(_skip_reason() is not None, reason=_skip_reason() or "")


@pytest.mark.parametrize(("framework", "image", "package", "version"), TARGETS)
def test_sbom_record_is_fresh_and_honest(
    framework: str, image: str, package: str, version: str
) -> None:
    docker = docker_path()
    assert docker is not None
    inspected = image_identity(docker, image)
    if inspected is None:
        pytest.skip(f"{image} imajı yerelde yok")
    live_id, _ = inspected
    record_path = _ARTIFACTS / f"{framework}.sbom.json"
    if not record_path.is_file():
        pytest.skip(
            f"{record_path.name} kaydı henüz üretilmedi"
            " — scripts/record_image_sbom.py koşun"
        )
    doc = json.loads(record_path.read_text(encoding="utf-8"))
    # Kayıt BAYAT DEĞİL: kayıttaki imaj hâlâ yereldeki imajın kendisi.
    assert doc["image_id"] == live_id, (
        "SBOM kaydı başka bir imaja ait — scripts/record_image_sbom.py yeniden koşulmalı"
    )
    assert doc["pinned_match"] is True, doc["pinned_expectation"]
    versions = {
        str(pkg.get("name", "")).lower(): str(pkg.get("version", ""))
        for pkg in doc["packages"]
    }
    assert versions.get(package) == version, versions.get(package)
    # Envanter kaynağı sözleşmesi (opsiyonel alan; eski kod pip varsayar):
    # Python imajlarında pip, mastra Node imajında npm ZORUNLU beyan edilir.
    if framework == "mastra":
        assert doc.get("inventory_source") == "npm ls --depth=0 --json", (
            doc.get("inventory_source")
        )
    else:
        assert doc["inventory_method"].startswith("pip list"), doc["inventory_method"]
        # Eski pip kayıtlarında alan YOKTUR (pip varsayımı geçerli kalır);
        # varsa değeri pip envanteri olmalı.
        assert doc.get("inventory_source", "pip list --format=json") == "pip list --format=json"
