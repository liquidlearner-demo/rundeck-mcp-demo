# MCP gateway that mirrors the Rundeck gateway's tool names onto AWX's REST API,
# so the same incident.io skills drive either automation backend.
FROM python:3.12-slim

RUN pip install --no-cache-dir "fastmcp>=2.3" "httpx>=0.27"

WORKDIR /app
COPY server.py .

EXPOSE 8801
HEALTHCHECK --interval=10s --timeout=5s --retries=6 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8801/healthz',timeout=4)" || exit 1

CMD ["python", "server.py"]
