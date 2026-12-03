# ADR-0004 prototip adımı: crewai worker'ı izole OCI imajında.
#
# Dürüst kapsam: bu imaj SDK köprüsünü (sdk_bridge) konteyner içinde koşar.
# İmaj pinli gerçek SDK (crewai==1.15.47) içerir; çalışma anında ağ YOK
# (docker run --network none), kök dosya sistemi salt-okunur, kullanıcı
# non-root (65534) ve tüm yetenekler düşürülmüştür.
# Ayrıca: crewai/smolagents gibi kütüphanelerin import anındaki dotenv
# auto-load'u sdk_bridge nötrleştirir — imaj içi koşum sağlayıcı
# yapılandırmasını yalnız parent'ın açıkça geçirdiği env'den alır.
FROM python:3.12-slim

WORKDIR /app

COPY packages/contracts/python /app/packages/contracts/python
COPY packages/kernel /app/packages/kernel
COPY packages/worker-sdk/python /app/packages/worker-sdk/python
COPY services/model_gateway /app/services/model_gateway
COPY benchmarks/pilot /app/benchmarks/pilot

RUN pip install --no-cache-dir \
    "crewai==1.15.47" \
    "pydantic>=2.10,<3" \
    "pydantic-settings>=2.0,<3" \
    "structlog>=24,<25" \
    "tiktoken>=0.8,<1" \
    "httpx>=0.27,<1" \
    "pyyaml>=6,<7"

ENV PYTHONPATH=/app/packages/kernel/src:/app/packages/contracts/python/src:/app/packages/worker-sdk/python/src:/app/services/model_gateway/src:/app
ENV PYTHONUNBUFFERED=1
# crewai import anında kullanıcı veri DB'sini $HOME altına kurmaya çalışır;
# non-root'un HOME'u (/nonexistent) salt-okunur rootfs'te yazılamaz. HOME'u
# konteynerin TEK yazılabilir alanı olan 16MB tmpfs'e (/tmp) bağlamak izolasyon
# sözleşmesini değiştirmez (ağ yok, cap yok, rootfs salt-okunur).
ENV HOME=/tmp

# ADR-0004: non-root kullanıcı (nobody).
USER 65534:65534

# Protokol: stdin'e tek JSON görev; stdout'a JSONL olaylar + sdk_run_summary.
ENTRYPOINT ["python", "-m", "benchmarks.pilot.sdk_bridge", "--framework", "crewai"]
