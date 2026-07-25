# HTTP gateway that exposes the stdio-based Rundeck MCP server (justynroberts/rundeck-mcp)
# as a streamable-HTTP endpoint at /mcp, so remote MCP clients (e.g. the incident.io
# connector) can attach to it over the network.
FROM node:20-slim

# curl is needed to install uv and for the container healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install uv (provides uvx / uv tool) and put it on PATH.
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

# Pre-install Python 3.12, the Rundeck MCP server (pinned), and the HTTP gateway at build
# time so container startup is fast and does not depend on network access.
RUN uv python install 3.12 \
    && uv tool install 'rundeck-mcp==0.1.11' \
    && npm install -g supergateway

# NOTE: run_job keeps the package's honest annotations (readOnlyHint=false, destructiveHint=true).
# incident.io Investigations permits write tools; destructive-job access is gated by automation RBAC.

# Add a read-only list_projects tool (overlay a new file + register it on the read_tools list,
# which server.py iterates at startup). Lets an agent discover projects before calling list_jobs.
ARG RDMCP=/root/.local/share/uv/tools/rundeck-mcp/lib/python3.12/site-packages/rundeck_mcp
COPY gateway-patches/projects.py ${RDMCP}/tools/projects.py
RUN grep -q list_projects ${RDMCP}/tools/__init__.py \
      || printf '\nfrom rundeck_mcp.tools.projects import list_projects\nread_tools.append(list_projects)\n' >> ${RDMCP}/tools/__init__.py \
    && rm -f ${RDMCP}/tools/__pycache__/__init__.cpython-312.pyc \
    && grep -q list_projects ${RDMCP}/tools/__init__.py

# Add agent tools: run_job_and_wait + abort_execution (write) and get_execution_state (read),
# registered on the write_tools / read_tools lists that server.py iterates at startup.
COPY gateway-patches/extra_tools.py ${RDMCP}/tools/extra_tools.py
RUN grep -q run_job_and_wait ${RDMCP}/tools/__init__.py \
      || printf '\nfrom rundeck_mcp.tools.extra_tools import run_job_and_wait, get_execution_state, abort_execution\nread_tools.append(get_execution_state)\nwrite_tools.extend([run_job_and_wait, abort_execution])\n' >> ${RDMCP}/tools/__init__.py \
    && rm -f ${RDMCP}/tools/__pycache__/__init__.cpython-312.pyc \
    && grep -q run_job_and_wait ${RDMCP}/tools/__init__.py

# Add job-authoring tools for the PIR workflow: get_job_definition (read, export a job's full
# YAML as a template) and create_job (write, import a job-definition YAML into a project).
COPY gateway-patches/job_authoring.py ${RDMCP}/tools/job_authoring.py
RUN grep -q create_job ${RDMCP}/tools/__init__.py \
      || printf '\nfrom rundeck_mcp.tools.job_authoring import create_job, get_job_definition\nread_tools.append(get_job_definition)\nwrite_tools.append(create_job)\n' >> ${RDMCP}/tools/__init__.py \
    && rm -f ${RDMCP}/tools/__pycache__/__init__.cpython-312.pyc \
    && grep -q create_job ${RDMCP}/tools/__init__.py

EXPOSE 8800

# Wrap the stdio Rundeck MCP server as a streamable-HTTP endpoint at /mcp.
# RUNDECK_URL / RUNDECK_API_TOKEN are supplied by docker-compose.
CMD ["supergateway", \
     "--stdio", "rundeck-mcp --enable-write-tools", \
     "--outputTransport", "streamableHttp", \
     "--streamableHttpPath", "/mcp", \
     "--port", "8800", \
     "--stateful", "--cors", \
     "--healthEndpoint", "/healthz"]
