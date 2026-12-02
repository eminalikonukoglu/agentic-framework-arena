# arena-mcp-server — Agentic Arena MCP Sunucusu

MCP (Model Context Protocol) sunucusu: Claude Desktop, Codex CLI, Gemini CLI
gibi MCP istemcileri bu paket üzerinden **Arena REST kontrol düzlemini**
(`apps/api`, varsayılan `http://127.0.0.1:8080`) sürer.

- **Taşıyıcılar:** stdio (satır-bazlı JSON-RPC 2.0, varsayılan) ve streamable
  HTTP (`--http`, `POST /mcp`, `ARENA_MCP_PORT`, varsayılan **8081**).
- **Bağımlılıklar:** yalnız `httpx`. Resmi `mcp` SDK'sı bu ortamda
  kurulamadığından protokol elle uygulandı (JSON-RPC 2.0; initialize, ping,
  tools/*, resources/* metotları).
- **Arka uç:** `ARENA_API_URL` (vars. `http://127.0.0.1:8080`). API kapalıysa
  araçlar net hata döndürür: *“API çalışmıyor — run_system.bat ile başlatın”*.
  POST uçları 201/202 durum kodları başarı sayılır.
- **Kimlik doğrulama:** `ARENA_MCP_TOKEN` set ise HTTP taşıyıcısı
  `Authorization: Bearer <token>` ister; unset ise tamamen açıktır (yerel
  kullanım). `ARENA_API_TOKEN` set ise REST çağrılarına bearer olarak iletilir.

## Ortam Değişkenleri

| Değişken | Varsayılan | Anlamı |
| --- | --- | --- |
| `ARENA_API_URL` | `http://127.0.0.1:8080` | Arena REST API taban adresi |
| `ARENA_MCP_PORT` | `8081` | `--http` dinleme limanı |
| `ARENA_MCP_TOKEN` | *(unset)* | Set ise MCP HTTP ucu bearer token ister |
| `ARENA_API_TOKEN` | *(unset)* | Set ise API isteklerine bearer eklenir |
| `ARENA_MCP_TIMEOUT` | `120` | REST çağrı zaman aşımı (saniye) |

## Kurulum ve Çalıştırma

```bat
uv sync                     :: arena-mcp-server workspace üyesidir; .venv'e kurulur
python -m arena_mcp         :: stdio sunucu (Claude Desktop/Codex/Gemini CLI)
python -m arena_mcp --http  :: streamable HTTP (http://127.0.0.1:8081/mcp)
```

`uv sync` çalıştırılmamışsa repo kuralı da geçerlidir:
`set PYTHONPATH=%REPO%\services\mcp_server\src;%PYTHONPATH%` ile aynı komutlar
çalışır (bkz. `run_system.bat`).

## Claude Desktop Yapılandırması

`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "arena": {
      "command": "uv",
      "args": ["run", "--directory", "<repo>", "python", "-m", "arena_mcp"]
    }
  }
}
```

`<repo>` yerine depo kökünü yazın (ör. `C:\\Users\\me\\agentic_framework_arena`).
Codex CLI / Gemini CLI için aynı komutu kendi MCP yapılandırma biçimlerinde
kullanın. Token gerektiren kurulumda `"env": {"ARENA_MCP_TOKEN": "..."}` ekleyin.

## Araçlar

| Araç | REST ucu | Açıklama |
| --- | --- | --- |
| `list_frameworks` | `GET /v1/frameworks` | Framework kataloğu (id, ad, manifest durumu) |
| `create_project` | `POST /v1/projects` (201) | Yeni proje açar |
| `create_spec` | `POST /v1/projects/{id}/specs` (201) | Görev şartnamesi ekler (`task_data`) |
| `approve_spec` | `POST /v1/specs/{id}/approve?expected_hash=…` | Kabul kriterlerini onaylar (`spec_hash` ile) |
| `create_experiment` | `POST /v1/experiments` (201) | Onaylı şartnameden deney açar |
| `build_experiment` | `POST /v1/experiments/{id}/build` (202) | Aday framework worker'larını üretir |
| `run_experiment` | `POST /v1/experiments/{id}/run` (202) | Deneyi başlatır |
| `get_status` | `GET /v1/experiments/{id}` | Kompakt durum: ilerleme, aday F1'leri, kullanım |
| `get_events` | `GET /v1/experiments/{id}/events?after=N` | Olay akışı (`seq` imleciyle) |
| `get_results` | `GET /v1/experiments/{id}/comparison` | Özet tablo: framework / durum / F1 / token |
| `export_report` | `GET /v1/experiments/{id}/report.md` | Markdown rapor |

Önerilen akış: `list_frameworks → create_project → create_spec →
approve_spec → create_experiment → build_experiment → run_experiment →
get_status/get_events (yoklama) → get_results → export_report`.

## Kaynaklar (resources)

| URI | İçerik |
| --- | --- |
| `arena://system/health` | `/healthz` + `/readyz` birleşik sağlık durumu |
| `arena://experiments` | Deney listesi (özet) |
| `arena://experiments/{id}` | Deney detayı (`candidate_details`, ölçümler) |

## Testler

```bat
pytest services/mcp_server -q
```

Tüm testler `httpx.MockTransport` ile sahte REST arkasında koşar; ağ çağrısı
YOK. Kapak: araç şemaları (`tools/list`), tam mutlu yol zinciri
(create_project → … → get_results → export_report) ve hata yayılımı
(API kapalı → Türkçe hata metni, 404/400 zarfları, hash uyuşmazlığı).
