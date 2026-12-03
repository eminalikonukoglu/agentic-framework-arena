"""Native framework worker execution, evaluation and telemetry for experiments.

Every framework worker in ``runtimes/<id>/skeleton/main.py`` is executed through the real
``WorkerProtocol`` (JSONL events). Wall-clock time, events and outputs are measured here;
quality is scored against the labeled fixtures in ``benchmarks/fixtures``.
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from arena_contracts import ArenaEvent, CriterionPolicy, RunSpec
from arena_evaluation.domain.evaluator import EvaluationEngine
from arena_gateway.domain.token_counter import count_tokens
from arena_gateway.runtime import get_gateway
from arena_kernel.ids import generate_id
from arena_worker_sdk.protocol import WorkerProtocol

from arena_api import sdk_executor

ROOT = Path(__file__).resolve().parents[4]
RUNTIMES_DIR = ROOT / "runtimes"
FIXTURE_DIR = ROOT / "benchmarks" / "fixtures" / "doc-review"

# Stok senaryo kataloğu: her senaryo KENDİ public+held-out çiftini taşır
# (yeni senaryo ekleme = yeni ÇİFT; yalnız held-out dosyası değil).
SCENARIOS: dict[str, Path] = {
    "doc-review": FIXTURE_DIR,
    "doc-review-logistics": ROOT / "benchmarks" / "fixtures" / "doc-review-logistics",
}
DEFAULT_SCENARIO = "doc-review"

# F-21: duration differences below this many milliseconds count as a speed tie.
SPEED_TIE_MS = 10.0

# UI display name -> framework id (single source of truth for the web client too)
FRAMEWORK_IDS: dict[str, str] = {
    "LangGraph": "langgraph",
    "Google ADK": "google-adk",
    "OpenAI Agents": "openai-agents",
    "CrewAI": "crewai",
    "Pydantic AI": "pydantic-ai",
    "Agno": "agno",
    "LlamaAgents": "llama-agents",
    "Smolagents": "smolagents",
    "Mastra": "mastra",
    "Microsoft AF": "microsoft-af",
}
DEFAULT_FRAMEWORKS = list(FRAMEWORK_IDS.values())

MANIFEST_REQUIRED_KEYS = ("id", "upstream", "runtime", "package", "release_version", "worker_protocol", "capabilities")

_evaluator = EvaluationEngine()


class RunCancelled(Exception):
    """Raised inside a worker when the experiment was cancelled."""


class RunLimitExceeded(Exception):
    """Raised inside a worker when it exceeded a RunSpec budget (max_calls)."""


class _AnyEvent:
    """Birden fazla ``threading.Event``'in tek bir 'herhangi biri set'li görünümü (REV-3 D1).

    Koşu düzeyi iptal (watchdog) ile deney düzeyi kullanıcı iptali AYRI event'lerde
    tutulur; işçi protokolü ikisini de gözlemleyebilir ama watchdog yalnız kendi
    koşu event'ini set eder — deneyin diğer framework'leri etkilenmez.
    """

    def __init__(self, *events: threading.Event) -> None:
        self._events = [event for event in events if event is not None]

    def is_set(self) -> bool:
        return any(event.is_set() for event in self._events)


class CapturingProtocol(WorkerProtocol):
    """WorkerProtocol that keeps the JSONL events in memory instead of writing to stdout.

    ``cancel_flag`` cooperative-cancellation kaynağıdır (REV-3 D1): normalde koşu
    düzeyi event (watchdog), çağıran deney düzeyi kullanıcı iptalini de içeren
    birleşik bir görünüm (_AnyEvent) geçirir. İşçi iptali her olay / model-çağrı
    sınırında gözlemlenir. RunSpec bütçeleri (``max_calls``) da burada uygulanır
    (ADR-0005 watchdog sözleşmesi).
    """

    def __init__(
        self,
        spec: RunSpec,
        sink: Callable[[ArenaEvent], None],
        cancel_flag: threading.Event | _AnyEvent | None = None,
    ) -> None:
        super().__init__(spec)
        self._sink = sink
        self._cancel_flag = cancel_flag
        self._model_calls = 0

    @property
    def is_cancelled(self) -> bool:
        if self._cancel_flag is not None and self._cancel_flag.is_set():
            return True
        return self._is_cancelled

    def emit_event(self, event_type: str, payload: dict[str, Any]) -> ArenaEvent:
        if self.is_cancelled:
            raise RunCancelled()
        self._seq += 1
        event = ArenaEvent(
            event_id=generate_id("evt"),
            run_id=self.spec.run_id,
            candidate_id=self.spec.candidate_id,
            experiment_id=self.spec.experiment_id,
            phase="benchmark",
            seq=self._seq,
            timestamp=datetime.now(timezone.utc),
            type=event_type,
            payload=payload,
        )
        self._sink(event)
        return event

    def complete(
        self,
        step: str,
        payload: dict[str, Any],
        *,
        agent: str | None = None,
        system: str | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        if self.is_cancelled:
            raise RunCancelled()
        self._model_calls += 1
        if self._model_calls > self.spec.max_calls:
            raise RunLimitExceeded(f"max_calls={self.spec.max_calls} exceeded at step '{step}'")
        return super().complete(step, payload, agent=agent, system=system, max_tokens=max_tokens)


# --------------------------------------------------------------------------- manifests / sources


def runtime_dir(framework_id: str) -> Path:
    path = (RUNTIMES_DIR / framework_id).resolve()
    if RUNTIMES_DIR.resolve() not in path.parents or not path.is_dir():
        raise FileNotFoundError(framework_id)
    return path


def load_manifest(framework_id: str) -> dict[str, Any]:
    with open(runtime_dir(framework_id) / "manifest.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_skeleton_source(framework_id: str) -> str:
    return (runtime_dir(framework_id) / "skeleton" / "main.py").read_text(encoding="utf-8")


_STANDALONE_SHIM = '''"""Standalone worker (exported by Agentic Arena). No platform dependencies."""

import json
import sys
from typing import Any

RunSpec = Any


class WorkerProtocol:
    """Minimal stand-in that prints structured events as JSON lines."""

    def __init__(self) -> None:
        self._seq = 0

    def emit_event(self, event_type: str, payload: dict[str, Any]) -> None:
        self._seq += 1
        print(json.dumps({"seq": self._seq, "type": event_type, "payload": payload}), file=sys.stderr)

    def complete(self, step: str, payload: dict[str, Any], *, agent: str | None = None, system: str | None = None, max_tokens: int = 4096) -> dict[str, Any]:
        """Offline stand-in: exported workers run without the platform Model Gateway."""
        self._seq += 1
        print(json.dumps({"seq": self._seq, "type": "model.offline", "payload": {"step": step}}), file=sys.stderr)
        return {
            "model": "offline",
            "content": "",
            "request_id": None,
            "usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "reasoning_tokens": None,
                "cached_prompt_tokens": None,
                "usage_source": "unsupported",
            },
        }


'''


def standalone_source(framework_id: str) -> str:
    """Skeleton source rewritten so it runs without any arena_* package (ADR-009)."""
    source = load_skeleton_source(framework_id)
    kept = [
        line
        for line in source.splitlines()
        if not re.match(r"\s*from arena_(contracts|worker_sdk)\b", line)
    ]
    body = "\n".join(kept).strip("\n")
    # drop the original module docstring: the shim carries its own
    body = re.sub(r'^"""[\s\S]*?"""\n', "", body, count=1)
    entry = entrypoint_name(source)
    return (
        _STANDALONE_SHIM
        + body
        + f'\n\n\nif __name__ == "__main__":\n    print(json.dumps({entry}(None, WorkerProtocol())))\n'
    )


def entrypoint_name(source: str) -> str:
    match = re.search(r"^def (run_\w+_pipeline)\(", source, re.MULTILINE)
    if not match:
        raise ValueError("Worker entrypoint run_*_pipeline not found")
    return match.group(1)


def _load_module(framework_id: str, source: str | None = None) -> tuple[Any, str]:
    """Çalışma modülünü üretir: varsayılan diskteki iskelet; kaynak verilirse ajan
    zenginleştirmesiyle gelen metin (derlenip sentetik modüle yüklenir).

    Sentetik modülde ``__file__`` gerçek iskelet yolunu gösterir — böylece
    ``_fixture_documents`` benzeri ``Path(__file__)`` tabanlı yardımcılar hem
    zenginleştirilmiş hem referans kaynakta aynı davranır.
    """
    if source is None:
        code_text = load_skeleton_source(framework_id)
        path = runtime_dir(framework_id) / "skeleton" / "main.py"
    else:
        code_text = source
        path = runtime_dir(framework_id) / "skeleton" / "main.py"
    name = entrypoint_name(code_text)
    module_name = f"arena_worker_{framework_id.replace('-', '_')}"
    if source is None:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(framework_id)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    else:
        # Python 3.14'te importlib.util.ModuleSpec takma adı kaldırıldı;
        # kanonik ev importlib.machinery (tüm sürümlerde mevcut).
        module = importlib.util.module_from_spec(importlib.machinery.ModuleSpec(module_name, None))
        module.__file__ = str(path)  # sentinel path: fallback doküman çözümlemesi doğru çalışsın
        # Spek-tabanlı exec_module'ün aksine manuel exec() modülü sys.modules'a
        # eklemez; kayıtsız modülde tanımlanan @dataclass'lar Python 3.12+
        # meta-veri çözümlemesinde (dataclasses._is_type ->
        # sys.modules.get(cls.__module__).__dict__) NoneType AttributeError
        # verir. Modülü exec ÖNCESİ kaydet, hata durumunda temizle.
        sys.modules[module_name] = module
        try:
            exec(compile(code_text, str(path), "exec"), module.__dict__)  # noqa: S102 — güvenlik watchdog'u üretim anında bu kaynağı zaten denetledi
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
    return module, name


_CAPABILITY_VALUES = frozenset(
    {"verified", "declared", "pending_provider_probe", "unsupported", "unknown"}
)
_SIMULATION_MODES = frozenset({"reference-worker", "sdk-integration"})
_IMPLEMENTATION_MODES = frozenset({"embedded-sim", "native-worker"})
_STATUS_VALUES = frozenset(
    {
        "not_installed",
        "pulling",
        "ready_cold",
        "ready_warm",
        "busy",
        "degraded",
        "update_available",
        "blocked",
    }
)


def validate_manifest(manifest: dict[str, Any], framework_id: str) -> list[str]:
    """Manifest sözleşme denetimi — packages/contracts/schemas/framework-manifest.json ile hizalı.

    Gece döngüsü [5-03]: schema dosyası hiç yüklenmediği için manifest'ler kendi
    resmi şemasını ihlal edebiliyordu (declared enum-dışı, simulation/implementation
    tanımsız). Bağımlılıksız mini-doğrulayıcı, şemanın kritik kısımlarını zorlar:
    zorunlu anahtarlar + capabilities/simulation/implementation/status enum'ları.
    """
    errors = [f"missing key: {key}" for key in MANIFEST_REQUIRED_KEYS if key not in manifest]
    if manifest.get("id") not in (None, framework_id):
        errors.append(f"id mismatch: {manifest.get('id')} != {framework_id}")
    if manifest.get("worker_protocol") not in (None, 1):
        errors.append("unsupported worker_protocol")
    capabilities = manifest.get("capabilities")
    if not isinstance(capabilities, dict):
        errors.append("capabilities bir eşleme olmalı")
    else:
        for key, value in capabilities.items():
            if value not in _CAPABILITY_VALUES:
                errors.append(f"capability {key}: tanımsız değer {value!r} (şema enum'u dışında)")
    simulation = manifest.get("simulation")
    if simulation is not None and simulation not in _SIMULATION_MODES:
        errors.append(f"simulation: tanımsız değer {simulation!r}")
    implementation = manifest.get("implementation")
    if implementation is not None and implementation not in _IMPLEMENTATION_MODES:
        errors.append(f"implementation: tanımsız değer {implementation!r}")
    status = manifest.get("status")
    if status is not None and status not in _STATUS_VALUES:
        errors.append(f"status: tanımsız değer {status!r}")
    return errors


# --------------------------------------------------------------------------- fixtures / evaluation


class ScenarioNotFoundError(ValueError):
    """Bilinmeyen stok senaryo id'si (SCENARIOS kataloğunda yok)."""

    def __init__(self, scenario_id: str) -> None:
        super().__init__(
            f"Bilinmeyen senaryo: {scenario_id!r} — bilinen senaryolar: {sorted(SCENARIOS)}"
        )


def fixture_state(scenario_id: str = DEFAULT_SCENARIO) -> dict[str, Any]:
    """Verify fixture integrity (sha256 vs manifest) and read the labeled conflict count.

    D5 sampleCount uygulaması (denetim kapanışı): artık TÜM held-out örnekleri
    okunur — her örnek kendi etiket sayısını ve (varsa) aspect tanımlarını taşır.
    ``labeled_conflicts`` geriye dönük uyumluluk için ilk örneğin etiketi kalır;
    çok örnekli seçim ``plan_sample_selection`` ile yapılır.

    ``scenario_id`` stok senaryo kataloğundan (``SCENARIOS``) seçer: her senaryo
    kendi public+held-out ÇİFTİNE sahiptir. Bilinmeyen senaryo id'si
    ScenarioNotFoundError ile patlar (sessizce varsayılana düşmez — dürüst
    fail-fast).
    """
    fixture_dir = SCENARIOS.get(scenario_id)
    if fixture_dir is None:
        raise ScenarioNotFoundError(scenario_id)
    manifest = json.loads((fixture_dir / "manifest.json").read_text(encoding="utf-8"))
    verified = True
    for entry in [*manifest["public_samples"], *manifest["held_out_samples"]]:
        data = (fixture_dir / entry["path"]).read_bytes().replace(b"\r\n", b"\n")  # autocrlf-safe
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            verified = False
    held_out_entries: list[dict[str, Any]] = []
    for entry in manifest["held_out_samples"]:
        held_out = (fixture_dir / entry["path"]).read_text(encoding="utf-8")
        match = re.search(r"çelişki sayısı:\s*(\d+)", held_out)
        labeled = int(match.group(1)) if match else 0
        held_out_entries.append({
            "path": entry["path"],
            "labeled": labeled,
            "aspects": [dict(aspect) for aspect in entry.get("aspects", [])],
        })
    return {
        "benchmark_id": manifest["benchmark_id"],
        "scenario": scenario_id,
        "integrity_verified": verified,
        "labeled_conflicts": held_out_entries[0]["labeled"] if held_out_entries else 0,
        "held_out_samples": held_out_entries,
        # NOT: public_input senaryo klasörünü işaret eder; köprü klasördeki TÜM
        # .txt dosyalarını belge olarak okur (documents_from_input).
        "public_input": (
            f"benchmarks/fixtures/{scenario_id}/{manifest['public_samples'][0]['path']}"
        ),
    }


def plan_sample_selection(
    fixture: dict[str, Any] | None, acceptance_rule: dict[str, Any] | None
) -> dict[str, Any]:
    """acceptanceRule.sampleCount'ı GERÇEKTEN uygula (D5 kapanışı; denetim bulgusu).

    Seçim, deneyin held-out örnekleri üzerinde yapılır: istenen örnek sayısı kadar
    örnek (sabit sırayla) skora girer. İstenen sayı mevcut örnekten fazlaysa
    SESSİZCE kırpılmak yerine dürüst bir not üretilir. Etiket/aspect bulunmayan
    özel yükleme yolunda tek etiketle eski davranış korunur.

    Dönen şekil: {"requested", "available", "used", "labels": [int],
    "aspects": [...], "note": str | None}. ``labels`` boşsa etiket yoktur
    (unlabeled mod) — çağıran None etiketle skorlamaya devam eder.
    """
    samples = list((fixture or {}).get("held_out_samples") or [])
    if not samples:
        single = (fixture or {}).get("labeled_conflicts")
        labels = [int(single)] if isinstance(single, int) else []
        return {
            "requested": None,
            "available": 0 if single is None else 1,
            "used": len(labels),
            "labels": labels,
            "aspects": [],
            "note": None,
        }
    requested_raw = (acceptance_rule or {}).get("sampleCount")
    requested = int(requested_raw) if isinstance(requested_raw, int) and requested_raw > 0 else None
    used = samples if requested is None else samples[:requested]
    note = None
    if requested is not None and requested > len(samples):
        note = (
            f"sampleCount={requested} istenen doğrulama örneği sayısı mevcut held-out "
            f"örnek sayısını ({len(samples)}) aşıyor; {len(samples)} örnekle skorlandı."
        )
    aspects = list(used[0].get("aspects") or []) if used else []
    same_aspects = all((s.get("aspects") or []) == aspects for s in used)
    if len(used) > 1 and not same_aspects:
        # Aspect kümeleri örnekler arasında farklıysa aspect modu örnek bazında
        # tanımsızlaşır → dürüst geri dönüş: sayı-proxy modu.
        aspects = []
        note = (note + " " if note else "") + (
            "Held-out örneklerinin aspect tanımları farklı olduğundan aspect eşleştirmesi "
            "kapatıldı; sayı-proxy modunda çok örnekli ortalama kullanıldı."
        )
    return {
        "requested": requested,
        "available": len(samples),
        "used": len(used),
        "labels": [int(s["labeled"]) for s in used],
        "aspects": aspects,
        "note": note,
    }


def _proxy_f1(predicted: int | None, labeled: int) -> tuple[float, float, float]:
    """Sayı-proxy (mevcut davranış): yalnızca sayaçlar bilindiğinde çalışır."""
    tp = min(predicted or 0, labeled)
    precision = tp / predicted if predicted else 0.0
    recall = tp / labeled if labeled else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def match_conflict_aspects(
    output: dict[str, Any], labeled_aspects: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Predicted conflict ASPECT'lerini etiketli aspect'lerle eşleştir (A2 kapanışı).

    Sayı-proxy'nin ("min(predicted, labeled)") tam tersi burada dürüsttür: bir
    tahmin yalnızca tanımlı bir aspect ile eşleşirse doğru sayılır — yanlış
    konudaki çelişkiler precision'ı DÜŞÜRÜR, kaçırılan aspect'ler recall'ı
    düşürür. Eşleştirme deterministiktir: aspect adı veya anahtar kelimeler,
    tahminin aspect+detail metninde (casefold) aranır.

    Çıktıda çelişki LİSTESİ yoksa (yalnız sayaç bildiren işçiler) None döner —
    çağıran sayı-proxy moduna düşer.
    """
    conflicts: list[dict[str, Any]] = []
    for key in _CONFLICT_LIST_KEYS:
        value = output.get(key)
        if isinstance(value, list):
            conflicts = [item for item in value if isinstance(item, dict)]
            break
    if not conflicts:
        return None

    def text_of(item: dict[str, Any]) -> str:
        # Çeşitli iskeletlerin anahtar adları (llama-agents "details" kullanır,
        # mastra "field"): hepsi aynı eşleştirme havuzuna düşer.
        return " ".join(
            str(item.get(k, ""))
            for k in ("aspect", "detail", "details", "topic", "description", "summary", "field")
        ).casefold()

    remaining = [dict(aspect) for aspect in labeled_aspects if isinstance(aspect, dict)]
    matched: list[str] = []
    for item in conflicts:
        text = text_of(item)
        hit = None
        for aspect in remaining:
            name = str(aspect.get("aspect", "")).casefold()
            keywords = [str(k).casefold() for k in aspect.get("keywords", [])]
            if (name and name in text) or any(k and k in text for k in keywords):
                hit = aspect
                break
        if hit is not None:
            remaining.remove(hit)
            matched.append(str(hit.get("id", "")))
    return {
        "predicted": len(conflicts),
        "labeled": len(labeled_aspects),
        "matched_aspect_ids": matched,
        "missed_aspect_ids": [str(aspect.get("id", "")) for aspect in remaining],
    }


def custom_fixture_state(input_dir: Path, expected_conflicts: int | None) -> dict[str, Any]:
    """Kullanıcının yüklediği görev verisinden deney düzeyi fixture üretir.

    Yüklenen belgeler ``_stage_input_files`` tarafından ``<input_dir>/*.txt``
    olarak normalize edilir (iskeletler kardeş ``*.txt`` dosyalarını okur).
    Etiket yalnız kullanıcı beyan ettiyse (``expected_conflicts``) gelir; beyan
    edilmemişse ``labeled_conflicts=None`` döner ve skorlama dürüst "etiketsiz"
    modda çalışır — sıfırla doldurulmuş sahte F1 üretilmez.
    """
    files = sorted(p for p in input_dir.glob("*.txt") if p.is_file())
    if not files:
        raise RuntimeError("Yüklenen görev verisi .txt belgesi üretilemedi; yükleme bozuk görünüyor.")
    return {
        "benchmark_id": "custom-upload",
        "integrity_verified": True,
        "document_count": len(files),
        "labeled_conflicts": expected_conflicts,
        "label_source": "declared" if expected_conflicts is not None else "none",
        "public_input": str(files[0]),
    }


_CONFLICT_LIST_KEYS = ("conflicts", "discrepancies", "verified_contradictions", "contradictions")
_CONFLICT_COUNT_KEYS = ("conflict_count", "conflicts_detected", "contradictions_found")


def extract_conflict_count(output: dict[str, Any]) -> int | None:
    """Number of conflicts a worker reported, regardless of its native output shape.

    Gece döngüsü [6-01]: negatif sayı GEÇERSİZDİR — işçi "-5 çelişki" raporlarsa bu
    bir sayım değil şema ihlalidir; ``None`` döner ve ``valid_report_schema`` False
    olur. Böylece F1'in 1'i aşması ve ``eligible=True`` olması imkansızlaşır.
    """
    for key in _CONFLICT_LIST_KEYS:
        value = output.get(key)
        if isinstance(value, list):
            return len(value)
    for key in _CONFLICT_COUNT_KEYS:
        value = output.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def valid_report_schema(output: Any) -> bool:
    """Report schema: JSON object, status == completed and a recognisable conflict section."""
    return (
        isinstance(output, dict)
        and output.get("status", "completed") == "completed"
        and extract_conflict_count(output) is not None
    )


# --------------------------------------------------------------------------- kabul kuralı (REV-3 D4/D5)


def normalize_acceptance_rule(rule: Any) -> dict[str, Any] | None:
    """task_data['acceptanceRule'] alanını doğrulayıp normalize eder (D4/D5 ortak yol).

    Beklenen şekil UI ile aynı anahtarları taşır: metric, calculation, operator,
    minimumPercent (0<v≤100, sayıya çevrilebilir), sampleCount (>0 tamsayı),
    repetitions (>0 tamsayı), mandatoryFailure (metin). Alan yoksa/boşsa None
    döner; geçersiz değer Türkçe mesajla ValueError fırlatır (main.py bunu
    TASK_DATA_INVALID zarfına çevirir).

    Dürüst kapsam notu (D5): scorer şimdilik yalnız ``mandatoryFailure`` terimini
    çıktı metninde arar. ``sampleCount`` ile örnek seçimini sınırlandırmak için
    fixture şemasında (benchmarks/fixtures/doc-review/manifest.json) örnek düzeyi
    etiket/alt-küme alanı bulunmadığından bu kısım UYGULANMAZ; kural yine de
    experiment kaydına aynen kaydedilir. Sınır, sözlü vaatten fazlasını iddia
    etmemek için bilinçli kabul edilmiştir.
    """
    if rule is None:
        return None
    if not isinstance(rule, dict):
        raise ValueError("acceptanceRule bir JSON nesnesi olmalı.")
    normalized: dict[str, Any] = {}

    if rule.get("minimumPercent") is not None:
        raw = rule["minimumPercent"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValueError("acceptanceRule.minimumPercent sayıya çevrilebilir olmalı.")
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("acceptanceRule.minimumPercent sayıya çevrilemedi.") from exc
        if not math.isfinite(value) or not (0 < value <= 100):
            raise ValueError("acceptanceRule.minimumPercent 0'dan büyük 100'den küçük eşit bir sayı olmalı.")
        normalized["minimumPercent"] = value

    if rule.get("sampleCount") is not None:
        raw = rule["sampleCount"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValueError("acceptanceRule.sampleCount sayıya çevrilebilir olmalı.")
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("acceptanceRule.sampleCount sayıya çevrilemedi.") from exc
        if not math.isfinite(value) or not value.is_integer() or value <= 0:
            raise ValueError("acceptanceRule.sampleCount 0'dan büyük bir tamsayı olmalı.")
        normalized["sampleCount"] = int(value)

    if rule.get("repetitions") is not None:
        raw = rule["repetitions"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValueError("acceptanceRule.repetitions sayıya çevrilebilir olmalı.")
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("acceptanceRule.repetitions sayıya çevrilemedi.") from exc
        if not math.isfinite(value) or not value.is_integer() or value <= 0:
            raise ValueError("acceptanceRule.repetitions 0'dan büyük bir tamsayı olmalı.")
        normalized["repetitions"] = int(value)

    if rule.get("mandatoryFailure") is not None:
        term = rule["mandatoryFailure"]
        if not isinstance(term, str):
            raise ValueError("acceptanceRule.mandatoryFailure bir metin olmalı.")
        term = term.strip()
        if term:
            normalized["mandatoryFailure"] = term

    return normalized or None


def score_output(
    output: Any,
    labeled: int | None,
    threshold: float,
    acceptance_rule: dict[str, Any] | None = None,
    *,
    labeled_aspects: list[dict[str, Any]] | None = None,
    extra_labels: list[int] | None = None,
) -> dict[str, Any]:
    """Score one worker output; D5: optional acceptance-rule evaluation.

    ``mandatoryFailure`` terimi çıktı metninde (JSON serileştirmesi üzerinden,
    büyük/küçük harf duyarsız) aranır; eşleşme o tekrarın hard-gate değerlendirmesini
    düşürür — çağıran taraf (_run_candidate) bu tekrarı FAIL sayar.

    Etiketsiz mod (özel yükleme + beyan edilmemiş beklenen değer): ``labeled=None``
    iken F1 HESAPLANMAZ ve None raporlanır; uygunluk yalnız şema + zorunlu terim
    kapısına bağlıdır. Sıfırla doldurulmuş sahte bir F1 üretilmez — kalite metni
    "bilinmiyor" olarak aşağı akışa taşınır.

    A2 kapanışı — aspect eşleştirmesi: ``labeled_aspects`` verildiyse ve çıktı
    çelişki LİSTESİ taşıyorsa eşleşme aspect düzeyinde yapılır (``match_mode:
    "aspect"``); yanlış konudaki çelişki precision'ı gerçekten düşürür. Liste
    yoksa eski sayı-proxy modu korunur (``match_mode: "count-proxy"``) — ama
    artık mod HONEST şekilde etiketlenir.

    A3 kapanışı — çok örnekli skorlama: ``extra_labels`` (sampleCount seçiminin
    kalan held-out etiketleri) verildiyse sayı-proxy modunda etiket başına F1
    hesaplanıp ortalanır ve örnek başına skor ``sample_scores`` ile raporlanır.
    Aspect modunda tüm örnekler aynı aspect kümesini paylaştığından tek
    hesaplama yeterlidir (plan_sample_selection bunu garanti eder).
    """
    schema_ok = valid_report_schema(output)
    predicted = extract_conflict_count(output) if schema_ok else None
    if labeled is None:
        criteria = [
            _evaluator.evaluate_criterion("valid_schema", CriterionPolicy.REQUIRED, schema_ok, True, "json_schema"),
        ]
        result = {
            "schema_pass": schema_ok,
            "predicted_conflicts": predicted,
            "labeled_conflicts": None,
            "label_mode": "unlabeled",
            "match_mode": None,
            "precision": None,
            "recall": None,
            "conflict_f1": None,
            "eligible": _evaluator.check_hard_gates(criteria),
            "criteria": [c.model_dump(mode="json") for c in criteria],
        }
    else:
        aspect = match_conflict_aspects(output, labeled_aspects) if (labeled_aspects and output) else None
        if aspect is not None:
            # Aspect modu: gerçek eşleşme sayısından P/R/F1.
            tp = len(aspect["matched_aspect_ids"])
            precision = tp / aspect["predicted"] if aspect["predicted"] else 0.0
            recall = tp / aspect["labeled"] if aspect["labeled"] else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            match_mode = "aspect"
            sample_scores: list[dict[str, Any]] = [
                {"sample": 1, "labeled": aspect["labeled"], "match_mode": "aspect", "f1": round(f1, 4)}
            ]
        else:
            labels = [int(labeled)] + [int(x) for x in (extra_labels or []) if isinstance(x, int) and x >= 0]
            per_label = [_proxy_f1(predicted, lab) for lab in labels]
            precision = sum(p for p, _, _ in per_label) / len(per_label)
            recall = sum(r for _, r, _ in per_label) / len(per_label)
            f1 = sum(f for _, _, f in per_label) / len(per_label)
            match_mode = "count-proxy"
            sample_scores = [
                {
                    "sample": i + 1,
                    "labeled": lab,
                    "match_mode": "count-proxy",
                    "precision": round(p, 4),
                    "recall": round(r, 4),
                    "f1": round(f, 4),
                }
                for i, (lab, (p, r, f)) in enumerate(zip(labels, per_label))
            ]
        criteria = [
            _evaluator.evaluate_criterion("valid_schema", CriterionPolicy.REQUIRED, schema_ok, True, "json_schema"),
            _evaluator.evaluate_criterion("conflict_f1", CriterionPolicy.REQUIRED, round(f1, 4), threshold, "labeled_f1"),
        ]
        result = {
            "schema_pass": schema_ok,
            "predicted_conflicts": predicted,
            "labeled_conflicts": labeled,
            "label_mode": "declared",
            "match_mode": match_mode,
            "sample_scores": sample_scores,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "conflict_f1": round(f1, 4),
            "eligible": _evaluator.check_hard_gates(criteria),
            "criteria": [c.model_dump(mode="json") for c in criteria],
        }
        if aspect is not None:
            result["aspect_match"] = aspect
            result["labeled_aspects"] = aspect["labeled"]
    term = (acceptance_rule or {}).get("mandatoryFailure")
    if term:
        # Gece döngüsü: frontend çoklu hard-gate seçimini ", " ile birleştirip
        # gönderir; backend terimleri AYRI AYRI arar (herhangi birisi çıkarsa isabet).
        terms = [t.strip() for t in str(term).split(",") if t.strip()]
        haystack = json.dumps(output, ensure_ascii=False) if output is not None else ""
        lowered = haystack.casefold()
        hit_terms = [t for t in terms if t.casefold() in lowered]
        mandatory_hit = bool(hit_terms)
        criteria.append(
            _evaluator.evaluate_criterion(
                "mandatory_failure", CriterionPolicy.REQUIRED, not mandatory_hit, True, "mandatory_failure_term"
            )
        )
        result["mandatory_failure_hit"] = mandatory_hit
        result["mandatory_failure_term"] = term
        result["mandatory_failure_terms_hit"] = hit_terms
        # eligible artık üçüncü REQUIRED kriteri de kapsar (eşleşmede False).
        result["eligible"] = _evaluator.check_hard_gates(criteria)
        result["criteria"] = [c.model_dump(mode="json") for c in criteria]
    return result


# --------------------------------------------------------------------------- telemetry


def _actor(event_type: str, payload: dict[str, Any]) -> str | None:
    for key in ("agent", "subagent", "node", "executor", "service", "team", "crew", "workflow", "id", "event"):
        value = payload.get(key)
        if isinstance(value, (str, int)):
            return str(value)
    return None


def build_telemetry(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive agent graph (nodes, directed links with message/token/handoff counts) from events.

    ``model.completion`` events carry the exact provider-reported token usage from the
    gateway ledger (ADR-0006) and contribute to ``exact_tokens``. Every other event
    contributes its payload volume, counted with the tiktoken BPE tokenizer (never a
    chars/4 heuristic); those counts are reported separately as ``derived_tokens`` so
    exact LLM consumption and derived payload volume are never conflated.
    """
    agents: list[str] = []
    links: dict[tuple[str, str], dict[str, int]] = {}
    previous: str | None = None
    for event in events:
        payload = event["payload"]
        exact = False
        if event["type"] == "model.completion":
            actor = payload.get("agent") or payload.get("step")
            if not isinstance(actor, str):
                continue
            source, target, handoff = previous or actor, actor, 0
            tokens = int(payload.get("total_tokens") or 0)
            exact = True
        elif "handoff" in event["type"] and isinstance(payload.get("from"), str) and isinstance(payload.get("to"), str):
            source, target = payload["from"], payload["to"]
            handoff = 1
            tokens = count_tokens(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        else:
            actor = _actor(event["type"], payload)
            if actor is None:
                continue
            source, target, handoff = previous or actor, actor, 0
            tokens = count_tokens(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        for name in (source, target):
            if name not in agents:
                agents.append(name)
        if source != target:
            link = links.setdefault(
                (source, target),
                {"messages": 0, "tokens": 0, "handoffs": 0, "exact_tokens": 0, "derived_tokens": 0},
            )
            link["messages"] += 1
            link["tokens"] += tokens
            link["handoffs"] += handoff
            if exact:
                link["exact_tokens"] += tokens
            else:
                link["derived_tokens"] += tokens
        previous = target
    return {
        "agents": agents,
        "links": [
            {
                "from": a,
                "to": b,
                "messages": v["messages"],
                "tokens": v["tokens"],
                "handoffs": v["handoffs"],
                "exact_tokens": v["exact_tokens"],
                "derived_tokens": v["derived_tokens"],
            }
            for (a, b), v in links.items()
        ],
    }


# --------------------------------------------------------------------------- execution


def run_worker(
    framework_id: str,
    experiment_id: str,
    candidate_id: str,
    repetition: int,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    cancel_flag: threading.Event | None = None,
    fixture: dict[str, Any] | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    """Run one repetition of a framework worker and return measurements.

    The worker entrypoint executes in a dedicated thread and is subject to the
    RunSpec ``watchdog_seconds`` deadline (ADR-0005): a hung worker fails its
    repetition instead of blocking the experiment forever. Cancellation is
    observed by the worker protocol itself, so runs abort at the next event or
    model-call boundary.

    REV-3 D1: watchdog zaman aşımı YALNIZ koşu düzeyi (run-local) iptal
    event'ini set eder; ``cancel_flag`` (deney düzeyi kullanıcı iptali) asla
    buradan yazılmaz — tek framework'ün asılması deneyin diğer framework'lerine
    sıçramaz. Kullanıcı iptali yalnız İÇERİ doğru yayılır: ``cancel_flag``
    protokole birleşik görünümle iletilir ve işçi kooperatif olarak durur.

    ``fixture`` verilirse girdi onun ``public_input`` alanından gelir (özel
    yükleme yolu); verilmezse stok doc-review fixture'ı doğrulanıp kullanılır.
    ``source`` verilirse çalıştırılan kod o metindir (ajan zenginleştirmesi);
    verilmezse diskteki referans iskelet çalışır (davranış değişmez).
    """
    input_ref = (fixture or fixture_state())["public_input"]
    module, entry = _load_module(framework_id, source)
    spec = RunSpec(
        run_id=generate_id("run"),
        candidate_id=candidate_id,
        experiment_id=experiment_id,
        input_ref=input_ref,
        repetition=repetition,
        gateway_base_url=os.getenv("ARENA_GATEWAY_BASE_URL", "http://127.0.0.1:8000/v1"),
        tool_broker_url=os.getenv("ARENA_TOOL_BROKER_URL", "http://127.0.0.1:8001/v1"),
        max_tokens=100000,
        max_calls=40,
        watchdog_seconds=600,
    )

    # B kapanışı — gerçek SDK koşumu: manifest "sdk-integration" diyor ve pilot
    # ortamı hazırsa tekrar pilot venv'inde GERÇEK SDK orkestrasyonuyla koşar.
    # Ortam hazır değilse koşum asla "sdk" gibi gösterilmez: `sdk.fallback`
    # olayı gerekçesiyle kaydedilir ve referans işçi yoluyla devam edilir.
    _sdk_fallback_reason: str | None = None
    if (
        source is None
        and not (cancel_flag is not None and cancel_flag.is_set())
        and sdk_executor.wants_sdk(framework_id, source)
    ):
        sdk_outcome = sdk_executor.run_sdk_repetition(
            framework_id=framework_id,
            run_id=spec.run_id,
            experiment_id=experiment_id,
            candidate_id=candidate_id,
            repetition=repetition,
            input_ref=input_ref,
            watchdog_seconds=float(spec.watchdog_seconds),
            on_event=on_event,
        )
        if sdk_outcome["status"] == "done":
            return sdk_outcome["result"]
        _sdk_fallback_reason = str(sdk_outcome.get("reason", "SDK yolu kullanılamadı"))

    events: list[dict[str, Any]] = []
    if _sdk_fallback_reason:
        events.append(
            {"seq": 0, "type": "sdk.fallback", "payload": {"reason": _sdk_fallback_reason, "framework_id": framework_id}}
        )

    def sink(event: ArenaEvent) -> None:
        record = {"seq": event.seq, "type": event.type, "payload": event.payload}
        events.append(record)
        if on_event:
            on_event(record)

    # D1: koşuya özel iptal event'i — watchdog yalnız bunu set eder.
    run_cancel = threading.Event()
    # Birleşik görünüm: koşu iptali VEYA deney düzeyi kullanıcı iptali (içeri doğru).
    watch = _AnyEvent(run_cancel, cancel_flag) if cancel_flag is not None else run_cancel
    protocol = CapturingProtocol(spec, sink, cancel_flag=watch)
    started = time.perf_counter()
    error: str | None = None
    output: Any = None
    if watch.is_set():
        error = "cancelled"
    else:
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"worker-{framework_id}")
        try:
            future: Future[Any] = pool.submit(getattr(module, entry), spec, protocol)
            output = future.result(timeout=spec.watchdog_seconds)
        except FutureTimeoutError:
            error = f"watchdog timeout after {spec.watchdog_seconds}s"
            # Python threads cannot be killed: signal cooperative cancellation so the
            # leaked worker stops issuing LLM calls / emitting events at its next
            # protocol boundary instead of burning tokens behind a dead run (report 03 §2.1).
            # D1: yalnız KOŞU düzeyi event set edilir; deney düzeyi cancel_flag'e
            # dokunulmaz, böylece deney sıradaki framework'lerle devam eder.
            protocol.cancel()
            run_cancel.set()
        except RunCancelled:
            error = "cancelled"
        except RunLimitExceeded as exc:
            error = f"budget exceeded: {exc}"
        except Exception as exc:  # worker failure is a measured outcome, not an API crash
            error = f"{type(exc).__name__}: {exc}"
        finally:
            pool.shutdown(wait=False)
    duration_ms = (time.perf_counter() - started) * 1000
    # Exact token usage for this run, straight from the canonical gateway ledger (ADR-0006).
    usage = get_gateway().run_usage(spec.run_id)
    return {
        "output": output,
        "events": events,
        "error": error,
        "duration_ms": duration_ms,
        "usage": usage,
        # B kapanışı: yürütme modu dürüstçe raporlanır (karşılaştırma/UI bunu gösterir).
        "execution_mode": "reference",
    }


def smoke_test(framework_id: str) -> dict[str, Any]:
    """Execute the worker once and report lifecycle / protocol conformance."""
    started = time.perf_counter()
    try:
        result = run_worker(framework_id, "exp_smoke", "can_smoke", 1)
    except Exception as exc:
        return {"passed": False, "error": f"{type(exc).__name__}: {exc}", "events": 0, "duration_ms": 0.0}
    passed = result["error"] is None and valid_report_schema(result["output"]) and len(result["events"]) > 0
    return {
        "passed": passed,
        "error": result["error"],
        "events": len(result["events"]),
        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def normalize_scores(candidates: list[dict[str, Any]]) -> None:
    """Fill quality/speed/token/reliability (0-100) from measured values, relative to the field."""
    done = [c for c in candidates if c.get("measured")]
    if not done:
        return
    # F-21: speed is judged on the median repetition duration; differences smaller
    # than SPEED_TIE_MS count as a tie so millisecond noise cannot crown a winner.
    durations = {
        c["id"]: c["measured"].get("median_duration_ms", c["measured"]["avg_duration_ms"]) for c in done
    }
    fastest = min(durations.values()) or 1e-6
    effective = {cid: (fastest if (dur - fastest) < SPEED_TIE_MS else dur) for cid, dur in durations.items()}
    lowest = min(c["measured"]["avg_tokens"] for c in done) or 1
    for c in done:
        m = c["measured"]
        avg_f1 = m.get("avg_f1")
        c["metrics"] = {
            # Etiketsiz koşumlarda (özel yükleme, beyan edilmemiş etiket) F1
            # hesaplanamaz: quality bilinmiyor demektir, 0'a ezilmez — None
            # taşınır ve sıralama uçlarında "bilinmiyor" olarak işaretlenir.
            "quality": round(avg_f1 * 100, 2) if avg_f1 is not None else None,
            "speed": round(100 * fastest / max(effective[c["id"]], 1e-6), 2),
            "token": round(100 * lowest / max(m["avg_tokens"], 1), 2),
            "reliability": round(100 * m["successes"] / max(m["repetitions"], 1), 2),
        }
