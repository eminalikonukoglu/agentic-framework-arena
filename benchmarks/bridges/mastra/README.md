# mastra köprüsü (TypeScript/Node.js)

Agentic Arena'nın 10. framework köprüsü: mastra'nın **gerçek SDK orkestrasyon
primitifleriyle** (`createWorkflow`/`createStep` → `.then` zinciri → `commit` →
`createRun` → `start`) doc-review pipeline'ını koşturur. Sahte döngü yoktur;
adım adımları Python köprüsüyle (`benchmarks/pilot/sdk_bridge.py::build_steps`)
birebir aynıdır: `read_documents` → `identify_conflicts` → `generate_report`.

## Koşum (sdk_executor sözleşmesi)

```text
node <repo>/benchmarks/bridges/mastra/node_bridge.mjs [--framework mastra]
```

- stdin: TEK JSON görev (`run_id`, `candidate_id`, `experiment_id`, `repetition`,
  `input_ref`, `documents: [{id, text}]`, `gateway_base_url`). Görevde belge
  yoksa gömülü örnek belgelere düşer (Python köprüsüyle aynı).
- stdout: JSONL — ArenaEvent satırları (`seq`, `type`, `payload`) + EN SONDA tek
  `sdk_run_summary` (anahtarlar Python köprüsüyle aynı: `output`, `error`,
  `sdk_versions`, `sdk_import_ms`, `model_id`, `usage_records`, `usage_totals`).
- stderr: kütüphane logları serbest; stdout yalnız protokol satırları taşır.
- Çıkış kodu: 0 başarı, 1 koşum hatası (dürüst `error` özetiyle), 2 geçersiz
  görev JSON'u (`invalid stdin task JSON` — Python ile aynı tek satır).

## Model tarafı (ağ YOK)

Model çağrıları gerçek mastra Agent hattından geçer: `Agent.generate(...)` →
AI SDK model adaptörü (`AISDKV5LanguageModel`) → `ai/test` `MockLanguageModelV2`
(LanguageModelV2 spec). Mock model, Python `MockProvider`'ın aynasıdır:
aldığı prompt'tan belgeleri çözer, `_deterministic_conflicts` kural denetimini
(`_DATE_RE`/`_MONEY_RE` — birebir ayna, parite fixture'larla sabitlenir)
üretir ve usage'ı **kendi sayaçlarıyla** raporlar (`usage_source: "mock"`;
`js-tiktoken` `o200k_base` — Python `tiktoken` sayımlarıyla birebir doğrulandı).

- `.env` yüklenmez (dotenv çağrısı yok; probe ile kanıtlandı: @mastra/core
  import anında auto-load etmiyor).
- `MASTRA_TELEMETRY_DISABLED=true` import'tan ÖNCE ayarlanır: izole imajda
  telemetri/ağ akışı hiç denenmez.

## Parite kanıtı

`parity_compare.py` (TEMP araç dosyası) ile: iki senaryonun TÜM public
fixture'ları + gömülü-belge yolu + geçersiz-stdin yolu Python köprüsü
(langgraph, pilot venv) çıktısıyla diff edildi — `status`, `conflict_count`,
`conflicts[*]`, özet anahtarları, olay `seq/type/payload` ve token sayıları
birebir (zamanlama ve koşuya özel rastgele `event_id`/`timestamp`/`request_id`
hariç; bayt düzeyi maske-diff de PASS).

## Bağımlılıklar

- `@mastra/core` 1.87.0 (npm `latest`; kurulu ve koşan sürüm — sürüm uydurma yok)
- `ai` 5.0.295 (yalnız `ai/test` mock yardımcıları için)
- `zod` 3.25.76 (workflow şemaları; @mastra/core peer aralığı `^3.25 || ^4`)
- `js-tiktoken` 1.0.21 (o200k_base rank'leri pakette gömülü — çevrimdışı sayım)
