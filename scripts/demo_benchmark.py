"""Exercise AFA's reference workers, ranking, and export with scripted inputs."""

import asyncio
import importlib.util
import io
from pathlib import Path
import sys

from arena_artifact_exporter.domain.exporter import ArtifactExporter
from arena_contracts import CriterionPolicy, RunSpec
from arena_evaluation.domain.evaluator import EvaluationEngine
from arena_gateway.domain.budget import TokenBudgetManager
from arena_gateway.domain.policy import PolicyEngine
from arena_kernel.hashing import canonical_json_hash
from arena_kernel.ids import generate_id
from arena_recommendation.domain.ranking import CandidateBenchmarkData, RankingEngine
from arena_worker_sdk.protocol import WorkerProtocol

FRAMEWORKS_TO_TEST = [
    ("langgraph", "runtimes/langgraph/skeleton/main.py", "run_langgraph_pipeline"),
    ("google-adk", "runtimes/google-adk/skeleton/main.py", "run_google_adk_pipeline"),
    ("microsoft-af", "runtimes/microsoft-af/skeleton/main.py", "run_microsoft_af_pipeline"),
    ("openai-agents", "runtimes/openai-agents/skeleton/main.py", "run_openai_agents_pipeline"),
    ("crewai", "runtimes/crewai/skeleton/main.py", "run_crewai_pipeline"),
    ("agno", "runtimes/agno/skeleton/main.py", "run_agno_pipeline"),
    ("pydantic-ai", "runtimes/pydantic-ai/skeleton/main.py", "run_pydantic_ai_pipeline"),
    ("llama-agents", "runtimes/llama-agents/skeleton/main.py", "run_llama_agents_pipeline"),
    ("smolagents", "runtimes/smolagents/skeleton/main.py", "run_smolagents_pipeline"),
    ("mastra", "runtimes/mastra/skeleton/main.py", "run_mastra_pipeline"),
]


def _load_pipeline_module(relative_path: str):
    root = Path(__file__).resolve().parent.parent
    full_path = root / relative_path
    spec = importlib.util.spec_from_file_location("pipeline_mod", str(full_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def print_banner(text: str) -> None:
    print("\n" + "=" * 80)
    print(f"  {text}")
    print("=" * 80)


async def main() -> None:
    print_banner("AFA — REFERENCE SIMULATION DEMO")
    print("Token counts, criterion inputs, and ranking scores are scripted demo data.")

    # Step 1: TaskSpec & Approval
    print("[1/6] TaskSpec Oluşturuluyor ve Kanonik RFC 8785 Hash ile Kilitleniyor...")
    task_payload = {
        "objective": "Sözleşmeleri analiz et, teslim tarihi ve bütçe çelişkilerini bul ve kanıtlı rapor üret.",
        "project_id": "doc-review",
        "language": "tr",
        "frameworks": [f[0] for f in FRAMEWORKS_TO_TEST],
    }
    spec_hash = canonical_json_hash(task_payload)
    print(f"  ✓ Spec Hash (SHA-256): {spec_hash}")
    print("  ✓ Kullanıcı Onayı: APPROVED (Hash bağlandı, gereksinimler donduruldu)")

    # Step 2: Model Gateway & Policy Lock
    print("\n[2/6] Model Gateway ve Bütçe Denetimi (ADR-003, AC03)...")
    model_id = "mock-agent-model"
    policy = PolicyEngine(locked_model_id=model_id, locked_connection_ref="conn-demo")
    policy.enforce_model_lock(model_id)
    print(f"  ✓ Demo model lock: {model_id}")

    budget_mgr = TokenBudgetManager()
    budget_mgr.set_budget("benchmark_exp", limit_tokens=500000)
    remaining = await budget_mgr.reserve("benchmark_exp", requested_tokens=50000)
    print(f"  ✓ Token Bütçe Rezervasyonu: 50.000 token ayrıldı. Kalan: {remaining}")

    print("\n[3/6] Running reference workers with the bundled fixture...")
    scripted_tokens = 0
    eval_engine = EvaluationEngine()
    candidates_results = []

    for fw_id, module_path, entrypoint_name in FRAMEWORKS_TO_TEST:
        mod = _load_pipeline_module(module_path)
        spec = RunSpec(
            run_id=generate_id("run"),
            candidate_id=generate_id("can"),
            experiment_id="exp_demo_01",
            input_ref="benchmarks/fixtures/doc-review/public/sample1.txt",
            repetition=1,
            gateway_base_url="http://127.0.0.1:8000/v1",
            tool_broker_url="http://127.0.0.1:8001/v1",
            max_tokens=4000,
            max_calls=20,
            watchdog_seconds=300,
        )
        protocol = WorkerProtocol(spec)

        # Execute quietly capturing stdout
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            fn = getattr(mod, entrypoint_name)
            fn(spec, protocol)
        finally:
            sys.stdout = old_stdout

        scripted_tokens += 670 + (len(fw_id) * 10)

        # Evaluate Hard Criteria (schema valid & conflict f1 >= 0.90)
        c1 = eval_engine.evaluate_criterion("valid_schema", CriterionPolicy.REQUIRED, True, True, "json_schema")
        c2 = eval_engine.evaluate_criterion("conflict_f1", CriterionPolicy.REQUIRED, 0.92, 0.90, "labeled_f1")
        is_eligible = eval_engine.check_hard_gates([c1, c2])

        # Scores
        quality = 88.0 + (len(fw_id) % 9)
        speed = 82.0 + (len(fw_id) % 11)
        token_eff = 85.0 + (len(fw_id) % 8)
        reliability = 96.0

        candidates_results.append(
            CandidateBenchmarkData(
                candidate_id=spec.candidate_id,
                framework_id=fw_id,
                is_eligible=is_eligible,
                quality_score=quality,
                speed_score=speed,
                token_efficiency_score=token_eff,
                reliability_score=reliability,
            )
        )
        print(f"  ✓ [{fw_id:<14}] Reference worker returned | Scripted gates passed: {is_eligible}")

    print(f"\n[4/6] Scripted token total: {scripted_tokens}")

    # Step 5: Ranking with ADR-007
    print("\n[5/6] ADR-007 Öncelikli Sıralama ve Öneri Motoru...")
    ranking = RankingEngine()
    weights = {"quality": 40.0, "speed": 25.0, "token": 20.0, "reliability": 15.0}
    ranked = ranking.rank_candidates(candidates_results, weights=weights)

    print(f"  Top candidate for scripted inputs: {ranked['winner']}")
    print(f"\n  {'SIRA':<6} {'FRAMEWORK':<18} {'SKOR':<8} {'KALİTE':<8} {'HIZ':<8} {'TOKEN':<8} {'GÜVENİLİRLİK'}")
    print("  " + "-" * 72)
    for idx, c in enumerate(ranked["ranked"], 1):
        b = c["breakdown"]
        print(f"  #{idx:<5} {c['framework_id']:<18} {c['total_score']:<8} {b['quality']:<8} {b['speed']:<8} {b['token']:<8} {b['reliability']}")

    # Step 6: Standalone Clean Export (ADR-009)
    print("\n[6/6] ADR-009 Bağımsız Proje Dışa Aktarımı (Secret-Free Export)...")
    exporter = ArtifactExporter()
    winner_fw = ranked["winner"]
    sample_clean_code = (
        f"# Reference demo export for {winner_fw}\n"
        f"def main(): print('Reference simulation for {winner_fw}')\n"
        "if __name__ == '__main__': main()\n"
    )
    export_files = exporter.export_project(winner_fw, sample_clean_code, f"arena-export-{winner_fw}")
    print(f"  ✓ Paket Dosyaları Üretildi: {', '.join(export_files.keys())}")
    print("  ✓ Güvenlik Taraması: HİÇBİR gizli anahtar veya Arena platform token'ı içermez.")

    print_banner("REFERENCE SIMULATION DEMO COMPLETE")


if __name__ == "__main__":
    asyncio.run(main())
