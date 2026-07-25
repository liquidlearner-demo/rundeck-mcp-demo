# Rundeck OSS + jq, so diagnostic jobs can parse Prometheus/Loki JSON responses.
# curl, bash and date are already present in the base image; jq is the only gap.
FROM rundeck/rundeck:6.0.1

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends jq \
    && rm -rf /var/lib/apt/lists/*
USER rundeck
