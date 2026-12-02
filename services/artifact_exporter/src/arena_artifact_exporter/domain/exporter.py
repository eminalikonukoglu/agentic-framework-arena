"""Standalone Secret-free Project Exporter (F5.4, ADR-009, GP §13.10)."""

import re
from typing import Any
from arena_kernel.errors import ArenaError

# Provider-style secret keys ("sk-..." followed by a long token), not words such as "task-".
_SECRET_PATTERN = re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}")


class ArtifactExporter:
    """Exports winning candidate pipeline as an independent, standalone codebase without secrets."""

    def export_project(
        self,
        framework_id: str,
        pipeline_code: str,
        project_name: str = "exported-agent",
    ) -> dict[str, str]:
        """Generate standalone files dictionary."""
        # Security hygiene check: ensure NO secret or master key leaked into export (ADR-009)
        if _SECRET_PATTERN.search(pipeline_code) or "ARENA_MASTER_KEY" in pipeline_code:
            raise ArenaError(
                code="EXPORT_SECRET_DETECTED",
                message="Export blocked: candidate source code contains hardcoded secrets",
                retryable=False,
            )

        # Dürüst konumlandırma (denetim bulgusu): paket PLATFORMSÜZ koşar ve
        # offline stand-in model shim'i kullanır — hiçbir API anahtarı okunmaz,
        # model çağrıları boş içerik döner. "Harici anahtarla çalışır" vaadi
        # yanlıştı; README artık gerçeği ve gerçek entegrasyon yolunu söyler.
        readme_content = f"""# {project_name}

Bu proje **Agentic Arena** tarafından üretilmiştir: {framework_id} kataloğu için
şartname onayından sonra oluşturulan işçi (worker) pipeline kodunu içerir.

## Bu paket gerçekte ne yapar?

`main.py` **platform Model Gateway'i olmadan** çalışır. Model çağrıları
(`protocol.complete`) offline stand-in shim'e gider:

- Ağ çağrısı yapılmaz, hiçbir API anahtarı okunmaz.
- Model yanıtı yerine boş içerik döner; çıktı, gerçek bir modelin üretimi DEĞİLDİR.
- Paket, pipeline'ın yapı/isim/bağlantı akışını ve olay üretimini gösterir.

## Gerçek bir modele bağlamak

Pipeline kodu `WorkerProtocol.complete(...)` sözleşmesiyle çağrı yapar. Gerçek
model için kendi sağlayıcınızı bu sözleşmeye bağlamanız gerekir (örneğin
platform Model Gateway'i veya doğrudan sağlayıcı SDK'nız). Platformda bu
sözleşmeyi yerine getiren referans: `services/model_gateway`.

## Kurulum ve Çalıştırma (offline mod)

```bash
pip install .
python main.py
```

veya Docker ile:

```bash
docker build -t {project_name} .
docker run {project_name}
```
"""

        dockerfile_content = f"""FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml main.py ./
# Not: pipeline kodu yalnızca stdlib kullanır; {framework_id} SDK'sı
# platform simülasyon katmanında koşar, bu pakete bağımlılık gerektirmez.
RUN pip install --no-cache-dir .
CMD ["python", "main.py"]
"""

        pyproject_content = f"""[project]
name = "{project_name}"
version = "0.1.0"
requires-python = ">=3.12"
# Pipeline kodu platform bağımlılığı olmadan koşar; model erişimi WorkerProtocol
# sözleşmesi üzerinden kendi entegrasyonunuzla sağlanır.
dependencies = []
"""

        return {
            "README.md": readme_content,
            "Dockerfile": dockerfile_content,
            "pyproject.toml": pyproject_content,
            "main.py": pipeline_code,
            ".env.example": (
                "# Bu paket offline shim ile çalışır: hiçbir model anahtarı okunmaz.\n"
                "# Gerçek model entegrasyonu için WorkerProtocol.complete'i kendi\n"
                "# sağlayıcınıza bağlayın (README: 'Gerçek bir modele bağlamak').\n"
            ),
        }
