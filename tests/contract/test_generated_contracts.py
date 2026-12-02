"""C1 kapanışı: contracts kod üretimi — drift kilidi + kapsam testleri.

Üretici (``scripts/generate_contracts.py``) şemalardan TS/Py tipleri üretir.
Bu testler şunu garanti eder:
1. Depodaki ``generated.ts`` / ``generated.py`` üreticinin çıktısıyla BAYT-BAYT aynıdır
   (şema değişirse üretim koşulmalı — sessiz sapma yok).
2. Her şemanın title'ı her iki dilde tip olarak üretilir.
3. Üretilen Python modülü import edilebilir ve enum şemaları Literal'a düşer.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts.generate_contracts import PY_OUT, SCHEMA_DIR, TS_OUT, load_schemas, render

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))


def test_generated_files_are_byte_identical_to_generator_output() -> None:
    ts_text, py_text = render()
    assert TS_OUT.read_text(encoding="utf-8") == ts_text, "generated.ts drift — `make contracts` koştur"
    assert PY_OUT.read_text(encoding="utf-8") == py_text, "generated.py drift — `make contracts` koştur"


def test_every_schema_title_exists_in_both_languages() -> None:
    ts_text = TS_OUT.read_text(encoding="utf-8")
    py_text = PY_OUT.read_text(encoding="utf-8")
    for filename, schema in load_schemas():
        title = schema.get("title")
        assert title, f"{filename}: title eksik"
        assert f"interface {title} {{" in ts_text, (filename, title)
        assert f"class {title}(TypedDict):" in py_text, (filename, title)


def test_generated_python_module_imports_and_maps_enums() -> None:
    package_root = REPO_ROOT / "packages" / "contracts" / "python" / "src"
    sys.path.insert(0, str(package_root))
    import arena_contracts.generated as generated

    # usage.json enum'u Literal'a düşmeli (mock kaynağı dahil).
    usage_schema = json.loads((SCHEMA_DIR / "usage.json").read_text(encoding="utf-8"))
    hints = generated.UsageRecord.__annotations__
    assert "usage_source" in hints
    for source in usage_schema["properties"]["usage_source"]["enum"]:
        assert f"'{source}'" in str(hints["usage_source"]), source

    # framework-manifest'in nested security TypedDict'i var.
    assert hasattr(generated, "FrameworkManifestSecurity")
    assert "scan_status" in generated.FrameworkManifestSecurity.__annotations__
