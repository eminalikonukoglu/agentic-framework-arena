# ADR-0004 prototip adımı: google-adk worker'ı izole OCI imajında.
#
# Dürüst kapsam: bu imaj B fazındaki gerçek SDK köprüsünü (sdk_bridge)
# konteyner içinde koşar. İmaj pinli gerçek SDK (google-adk==1.20.0) içerir;
# çalışma anında ağ YOK (docker run --network none), kök dosya sistemi
# salt-okunur, kullanıcı non-root (65534) ve tüm yetenekler düşürülmüştür.
# langgraph imajıyla aynı protokol: stdin'e tek JSON görev; stdout'a JSONL
# olaylar + sdk_run_summary. Bridge framework-filtrelidir: bu imajda yalnız
# google-adk kurulu olup eksik SDK import edilmaz, sürümü uydurulmaz.
FROM python:3.12-slim

WORKDIR /app

COPY packages/contracts/python /app/packages/contracts/python
COPY packages/kernel /app/packages/kernel
COPY packages/worker-sdk/python /app/packages/worker-sdk/python
COPY services/model_gateway /app/services/model_gateway
COPY benchmarks/pilot /app/benchmarks/pilot

# Pilot lock'taki gerçek SDK sürümü + köprünün minimum bağımlılıkları.
RUN pip install --no-cache-dir \
    "google-adk==1.20.0" \
    "pydantic>=2.10,<3" \
    "pydantic-settings>=2.0,<3" \
    "structlog>=24,<25" \
    "tiktoken>=0.8,<1" \
    "httpx>=0.27,<1" \
    "pyyaml>=6,<7"

ENV PYTHONPATH=/app/packages/kernel/src:/app/packages/contracts/python/src:/app/packages/worker-sdk/python/src:/app/services/model_gateway/src:/app
ENV PYTHONUNBUFFERED=1

# ADR-0004: non-root kullanıcı (nobody).
USER 65534:65534

ENTRYPOINT ["python", "-m", "benchmarks.pilot.sdk_bridge", "--framework", "google-adk"]
