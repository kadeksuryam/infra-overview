FROM python:3.12.9-slim
LABEL maintainer="infra-overview" \
      description="Infrastructure overview dashboard" \
      org.opencontainers.image.source="https://github.com/your-org/infra-overview"
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
RUN useradd -r -s /bin/false overview && mkdir -p /app/data /app/.ssh && chown -R overview:overview /app
USER overview
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/v1/health')" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
