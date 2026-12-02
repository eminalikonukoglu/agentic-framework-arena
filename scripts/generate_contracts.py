"""Contracts code generator (C1 kapanışı).

``packages/contracts/schemas/*.json`` dosyalarından şu çıktıları üretir:
- ``packages/contracts/typescript/src/generated.ts``  (arayüzler + birleşim tipleri)
- ``packages/contracts/python/src/arena_contracts/generated.py`` (TypedDict'ler)

Dürüstlük notu: bu üretici şemaların KULLANILAN alt kümesini destekler
(object/array/primitive, string enum, const, type-list birleşimleri,
additionalProperties enum'ları, tek seviye iç içe object). Şemaya eklenen
yeni bir yapı üreticide yoksa üretici HATA VERİR (sessizçe yanlış tip
üretmek yerine) — böylece üretim asla şemadan sapmış görünmez.

Kullanım: ``python scripts/generate_contracts.py [--check]``
- varsayılan: üret + yerinde yaz.
- ``--check``: üretimi geçici dizinde yapar, deposundaki dosyayla bayt-bayt
  karşılaştırır; fark varsa exit 1 (CI drift kilidi).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "packages" / "contracts" / "schemas"
TS_OUT = ROOT / "packages" / "contracts" / "typescript" / "src" / "generated.ts"
PY_OUT = ROOT / "packages" / "contracts" / "python" / "src" / "arena_contracts" / "generated.py"

_TS_PRIMITIVES = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean"}
_PY_PRIMITIVES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool"}


def _pascal(name: str) -> str:
    return "".join(part.capitalize() for part in str(name).replace("-", "_").split("_"))


def _nice_pascal(scope: str) -> str:
    """Kapsam yolunu koruyan PascalCase ('FrameworkManifest.security' →
    'FrameworkManifestSecurity' — 100 kolon sınırına sığan docstring)."""
    parts = re.split(r"[._\-]", scope)
    return "".join(part[0].upper() + part[1:] for part in parts if part)


class Generator:
    """Şema → ortak IR → TS/Py çıktısı (deterministik, şema sırasına bağlı)."""

    def __init__(self, schemas: list[tuple[str, dict[str, Any]]]) -> None:
        self.schemas = schemas
        self.ts_lines: list[str] = []
        self.py_lines: list[str] = []
        self.ts_nested: dict[str, str] = {}  # benzersiz iç tip adı → TS interface bloğu
        self.py_nested: dict[str, str] = {}  # benzersiz iç tip adı → Py TypedDict bloğu
        # İç içe tip adları ÖNCE tek geçişte atanır: TS ve Py aynı ada (ParentProp)
        # sahip olur — dil başına farklı ad üretme tutarsızlığı olmaz.
        self.nested_names: dict[str, str] = {}
        self._used_names: set[str] = set()
        for filename, schema in self.schemas:
            title = schema.get("title") or _pascal(Path(filename).stem)
            self._assign_nested_names(schema, title, title, root=True)

    def _assign_nested_names(
        self, schema: dict[str, Any], scope: str, visitor_name: str, *, root: bool
    ) -> None:
        """Ziyaretçilerin kapsam sözleşmesiyle birebir aynı yolu izleyip iç tip adlarını ayırır.

        Kural: KÖK şema düğümü ziyaretçide doğrudan title ile üretilir (kayıt
        ALINMAZ); diğer her object-with-properties düğümü adlandırılmış iç tip
        olur. ``visitor_name`` ziyaretçinin bu düğüm için kullanacağı addır.
        """
        if not isinstance(schema, dict):
            return
        if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
            # items, dizi alanıyla AYNI kapsamı paylaşır (ziyaretçi de öyle geçer).
            self._assign_nested_names(schema["items"], scope, visitor_name, root=False)
            return
        types = schema.get("type")
        if isinstance(types, list):
            for single in types:
                self._assign_nested_names(
                    {**schema, "type": single}, scope, visitor_name, root=False
                )
            return
        if types != "object" and "properties" not in schema:
            return
        properties = schema.get("properties")
        if not (isinstance(properties, dict) and properties):
            return
        if root:
            child_prefix = visitor_name
        else:
            base = _nice_pascal(scope)
            candidate = base
            suffix = 2
            while candidate in self._used_names:
                candidate = f"{base}{suffix}"
                suffix += 1
            self._used_names.add(candidate)
            self.nested_names[scope] = candidate
            child_prefix = candidate
        for prop, subschema in properties.items():
            child_scope = f"{child_prefix}.{prop}"
            self._assign_nested_names(subschema, child_scope, child_scope, root=False)

    # ------------------------------------------------------------------ helpers
    def _ts_inline(self, schema: dict[str, Any], scope: str) -> str:
        if "enum" in schema and schema["type"] == "string":
            return " | ".join(json.dumps(value) for value in schema["enum"])
        if "const" in schema:
            return json.dumps(schema["const"])
        types = schema.get("type")
        if isinstance(types, list):
            mapped = [
                self._ts_inline({**schema, "type": single}, scope)
                for single in types
                if single != "null"
            ]
            nulls = ["null"] if "null" in types else []
            return " | ".join([*mapped, *nulls]) if mapped or nulls else "unknown"
        if types == "string":
            return "string"
        if types in ("integer", "number"):
            return "number"
        if types == "boolean":
            return "boolean"
        if types == "array":
            items = schema.get("items") or {}
            if not items:
                # items tanımsız dizi = serbest dizi (ör. ErrorBody.details) — dürüst gevşek tip.
                return "readonly unknown[]"
            return f"readonly {self._ts_inline(items, scope)}[]"
        if types == "object" or (types is None and "properties" in schema):
            return self._ts_object_type(schema, scope)
        raise ValueError(
            f"Desteklenmeyen TS şema düğümü (kapsam: {scope}): " + json.dumps(schema)[:120]
        )

    def _ts_object_type(self, schema: dict[str, Any], scope: str) -> str:
        properties = schema.get("properties")
        additional = schema.get("additionalProperties")
        if isinstance(properties, dict) and properties:
            name = self._nested_name(scope)
            self.ts_nested[name] = self._ts_interface(name, schema, required=[])
            return name
        if isinstance(additional, dict):
            return f"Record<string, {self._ts_inline(additional, scope)}>"
        return "Record<string, unknown>"

    def _ts_interface(self, name: str, schema: dict[str, Any], required: list[str]) -> str:
        properties = schema.get("properties") or {}
        lines = [f"export interface {name} {{"]
        for prop, subschema in properties.items():
            key = prop if prop.isidentifier() else json.dumps(prop)
            optional = "" if prop in required else "?"
            prop_scope = f"{name}.{prop}"
            lines.append(f"  {key}{optional}: {self._ts_inline(subschema, prop_scope)};")
        lines.append("}")
        return "\n".join(lines)

    def _py_inline(self, schema: dict[str, Any], scope: str) -> str:
        if "enum" in schema and schema.get("type") == "string":
            return "Literal[" + ", ".join(json.dumps(value) for value in schema["enum"]) + "]"
        if "const" in schema:
            return f"Literal[{json.dumps(schema['const'])}]"
        types = schema.get("type")
        if isinstance(types, list):
            mapped = [
                self._py_inline({**schema, "type": single}, scope)
                for single in types
                if single != "null"
            ]
            nulls = ["None"] if "null" in types else []
            return " | ".join([*mapped, *nulls]) if mapped or nulls else "object"
        if types in _PY_PRIMITIVES:
            return _PY_PRIMITIVES[types]
        if types == "array":
            items = schema.get("items") or {}
            if not items:
                return "list[object]"
            return f"list[{self._py_inline(items, scope)}]"
        if types == "object" or (types is None and "properties" in schema):
            return self._py_object_type(schema, scope)
        raise ValueError(
            f"Desteklenmeyen Py şema düğümü (kapsam: {scope}): " + json.dumps(schema)[:120]
        )

    def _py_object_type(self, schema: dict[str, Any], scope: str) -> str:
        properties = schema.get("properties")
        additional = schema.get("additionalProperties")
        if isinstance(properties, dict) and properties:
            name = self._nested_name(scope)
            self.py_nested[name] = self._py_typed_dict(name, schema, required=[])
            return name
        if isinstance(additional, dict):
            return f"dict[str, {self._py_inline(additional, scope)}]"
        return "dict[str, object]"

    def _py_typed_dict(self, name: str, schema: dict[str, Any], required: list[str]) -> str:
        properties = schema.get("properties") or {}
        lines = [f"class {name}(TypedDict):"]
        if not properties:
            lines.append("    pass")
        for prop, subschema in properties.items():
            key = prop if prop.isidentifier() else json.dumps(prop)
            value = self._py_inline(subschema, f"{name}.{prop}")
            if prop in required:
                lines.append(f"    {key}: {value}")
            else:
                lines.append(f"    {key}: NotRequired[{value}]")
        return "\n".join(lines)

    def _nested_name(self, scope: str) -> str:
        """Pre-pass'ta atanan ortak iç tip adı (TS ve Py aynı adı kullanır)."""
        try:
            return self.nested_names[scope]
        except KeyError as exc:  # pragma: no cover — üretici hatası: sessiz ad uydurma yok
            message = f"İç tip adı atanmamış: {scope}"
            raise ValueError(message) from exc

    # ------------------------------------------------------------------- emit
    def generate(self) -> tuple[str, str]:
        ts_header = [
            "/* eslint-disable */",
            "// AUTO-GENERATED by scripts/generate_contracts.py — ELLE DÜZENLEME.",
            "// Kaynak: packages/contracts/schemas/*.json — yeniden üretim: `make contracts`.",
            "// Çıktı deterministiktir (drift kilidi: tests/contract).",
        ]
        py_header = [
            '"""AUTO-GENERATED by scripts/generate_contracts.py — ELLE DÜZENLEME."""',
            "",
            "# Kaynak: packages/contracts/schemas/*.json — yeniden üretim: `make contracts`.",
            "# Çıktı deterministiktir (drift kilidi: tests/contract).",
            "# Bu modül Yapısal (TypedDict) tiplerdir; çalışma zamanı pydantic modelleri",
            "# arena_contracts/__init__.py'de yaşar ve bilinçli olarak buraya re-export EDİLMEZ.",
            "from __future__ import annotations",
            "",
            "from typing import Literal, NotRequired, TypedDict",
        ]
        self.ts_lines, self.py_lines = list(ts_header), list(py_header)
        for filename, schema in self.schemas:
            title = schema.get("title") or _pascal(Path(filename).stem)
            required = list(schema.get("required") or [])
            if schema.get("type") != "object" or not schema.get("properties"):
                message = f"{filename}: üretici yalnız object şemaları destekler (title={title})"
                raise ValueError(message)
            self.ts_lines.append("")
            self.ts_lines.append(f"// --- {filename} ---")
            self.ts_lines.append(self._ts_interface(title, schema, required))
            self.py_lines.append("")
            self.py_lines.append(f"# --- {filename} ---")
            self.py_lines.append(self._py_typed_dict(title, schema, required))
        # İç içe tipler üst tiplerden ÖNCE gelmeli (TS interface hoisting yok;
        # Py TypedDict ileri referans string annotation'larla çözülür ama TS'te
        # sıralama derleyici için önemli değildir — yine de okunabilirlik için öne al).
        if self.ts_nested:
            self.ts_lines.append("")
            self.ts_lines.append("// --- nested object types ---")
            self.ts_lines.extend(self.ts_nested.values())
        if self.py_nested:
            self.py_lines.append("")
            self.py_lines.append("# --- nested object types ---")
            self.py_lines.extend(self.py_nested.values())
        return "\n".join(self.ts_lines) + "\n", "\n".join(self.py_lines) + "\n"


def load_schemas() -> list[tuple[str, dict[str, Any]]]:
    schemas: list[tuple[str, dict[str, Any]]] = []
    for path in sorted(SCHEMA_DIR.glob("*.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        schemas.append((path.name, schema))
    if not schemas:
        message = f"Şema bulunamadı: {SCHEMA_DIR}"
        raise RuntimeError(message)
    return schemas


def render() -> tuple[str, str]:
    return Generator(load_schemas()).generate()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Drift kontrolü: üret ve karşılaştır, yazma"
    )
    args = parser.parse_args()

    ts_text, py_text = render()
    if args.check:
        mismatches = []
        for path, generated in ((TS_OUT, ts_text), (PY_OUT, py_text)):
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if current != generated:
                mismatches.append(str(path.relative_to(ROOT)))
        if mismatches:
            print(f"DRIFT: üretici çıktısı depodaki dosyadan farklı: {', '.join(mismatches)}")
            print("`make contracts` (veya python scripts/generate_contracts.py) koşturun.")
            return 1
        print(f"Contracts up-to-date: {TS_OUT.relative_to(ROOT)}, {PY_OUT.relative_to(ROOT)}")
        return 0

    TS_OUT.write_text(ts_text, encoding="utf-8", newline="\n")
    PY_OUT.write_text(py_text, encoding="utf-8", newline="\n")
    print(f"Generated {TS_OUT.relative_to(ROOT)} and {PY_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
