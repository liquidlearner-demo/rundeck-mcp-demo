# Local Rundeck (OSS) test instance

Rundeck 6.0.1 backed by PostgreSQL 16, run via Docker Compose. Data persists in named
Docker volumes across restarts.

## Start

```bash
cd /Users/chris/Rundeck
docker compose up -d
```

First boot takes ~30–90s while Rundeck migrates its schema into Postgres. Watch progress:

```bash
docker compose logs -f rundeck
```

## Access

- URL: http://localhost:4440
- Login: `admin` / `admin`

> These are the stock demo credentials shipped in the image. Fine for a local test box —
> **do not expose this instance publicly as-is.**

## Stop / restart

```bash
docker compose stop      # stop, keep containers
docker compose start     # start again
docker compose restart   # restart
```

## Teardown

```bash
docker compose down       # remove containers, KEEP data (volumes)
docker compose down -v    # remove containers AND wipe all data
```

## MCP gateway (for remote clients like the incident.io connector)

The `mcp-gateway` service exposes the Rundeck MCP server (justynroberts/rundeck-mcp) over
**streamable HTTP** so a remote MCP client can attach to it across a network connector. It
wraps the stdio server with [supergateway](https://github.com/supercorp-ai/supergateway)
and talks to Rundeck internally as `http://rundeck:4440`.

- Endpoint: `http://localhost:8800/mcp`
- Health: `http://localhost:8800/healthz` → `ok`
- Built from `mcp-gateway.Dockerfile`; comes up with the stack (`restart: unless-stopped`).
- **Tools (12)** — the upstream 6 plus 6 added via build-time overlays in `gateway-patches/`
  (registered on the package's `read_tools`/`write_tools` lists):

  | Tool | Kind | Notes |
  | --- | --- | --- |
  | `list_projects` | read | *(added)* discover projects before `list_jobs` |
  | `list_jobs`, `get_job` | read | |
  | `list_executions`, `get_execution`, `get_execution_output` | read | |
  | `get_execution_state` | read | *(added)* per-step / per-node state |
  | `get_job_definition` | read | *(added)* export a job's full YAML (template for `create_job`) |
  | `run_job` | write | fire-and-forget (returns immediately) |
  | `run_job_and_wait` | write | *(added)* runs, waits, returns final output + DIAGNOSTIC SUMMARY in one call |
  | `abort_execution` | write | *(added)* stop a running execution |
  | `create_job` | write | *(added)* import a job-definition YAML — PIR workflow: `get_job_definition` → edit → `create_job`. Duplicate detection is by `uuid`: no uuid ⇒ always creates new (same-name duplicates possible); keep uuid + `dupe_option="update"` to overwrite |

  Annotations are honest: reads are `readOnlyHint: true`, writes are `destructiveHint: true`.
  Write tools need `--enable-write-tools` (already set in the CMD); incident.io Investigations
  permits them, with destructive-job access gated by incident.io automation RBAC.

To attach a remote MCP client (e.g. the incident.io connector) via a private-network
connector to this machine:

| Form field     | Value                                                        |
| -------------- | ------------------------------------------------------------ |
| Network access | Private network → your local-machine connector               |
| Server URL     | `http://localhost:8800/mcp` (use the host the connector sees) |
| Bearer Token   | Any non-empty value — **accepted but not enforced** (see below) |

> **Auth caveat:** supergateway does not validate an inbound bearer token, so the token the
> client sends is ignored. Access is gated by the private connector, not the token. To
> enforce the token, put an authenticating reverse proxy (e.g. Caddy) in front of 8800.

> **Token setup:** copy `.env.example` to `.env` and set `RUNDECK_API_TOKEN` (docker compose
> reads it automatically). Tokens are issued with the instance's 30-day max duration by
> default. For long-lived use, raise `rundeck.api.tokens.duration.max`
> (0 = unlimited) in Rundeck config and reissue a non-expiring token.

## Diagnostic jobs for the investigation agent

The `diagnostics-demo` project holds 10 read-only diagnostic runbooks the incident.io
investigation agent can run (via the 8800 gateway) to pull extra data during an incident.
They query the **ai-demo-harness** telemetry (Prometheus `:9090`, Loki `:3100`) from the
Rundeck node over `host.docker.internal`, and each ends with a machine-parseable block:

```
=== DIAGNOSTIC SUMMARY ===
result: healthy|unhealthy|error
detail: <one-line conclusion>
```

Definitions live in `jobs/diagnostics/*.yaml` (grouped `diagnostics`, tagged `diagnostic`).
Re-import after editing:
`curl -H "X-Rundeck-Auth-Token: $TOKEN" -H "Content-Type: application/yaml" -X POST \
"http://localhost:4440/api/47/project/diagnostics-demo/jobs/import?fileformat=yaml&dupeOption=update" \
--data-binary @jobs/diagnostics/<file>.yaml`

| Category | Job | Signal |
| --- | --- | --- |
| Service Health & Golden Signals | `service-health-probe` | `/healthz` + `/readyz` probe |
| | `service-error-rate` | Prometheus 5xx rate |
| | `service-latency` | Prometheus p50/p95/p99 |
| Dependencies & Saturation | `upstream-latency` | Prometheus upstream p95 (finds slow deps) |
| | `db-pool-saturation` | Prometheus DB pool utilisation |
| | `dependency-connectivity` | TCP + `/healthz` reachability |
| Logs, Locks & Recent Change | `recent-error-logs` | Loki error/warn logs |
| | `db-lock-diagnostics` | postgres-exporter lock/txn metrics |
| | `recent-restarts` | Prometheus process uptime (deploy signal) |
| Vendor health | `vendor-status-check` | Public status APIs of 10 enterprise SaaS vendors (Slack, Zoom, GitHub, Jira, Google Workspace, Cloudflare, Datadog, Stripe, Twilio, OpenAI) — run early to rule out vendor outages |

Maps to the harness fault scenarios: payment-outage → `upstream-latency` + `recent-error-logs`;
analytics-query → `db-lock-diagnostics` + `db-pool-saturation`; promo-checkout →
`service-error-rate` + `recent-error-logs`.

> Note: `jobs/diagnostics/*.yaml` follow the conventions in `~/rundeck-nexus-extension` and can
> be copied into that repo's `rundeck/jobs/diagnostics/` for source control.

## Template library (`_Templates` project)

The `_Templates` Rundeck project holds **33 sample jobs** modeled on the
[PagerDuty prompt library](https://www.pagerduty.com/prompt-library/), grouped by category:
diagnostics (8), container-management (6), database-management (4), storage-management (4),
finops (4), automation (7). Definitions live in `jobs/templates/*.yaml` (one file per category).

They are **authoring examples for the incident.io agent** — each is tagged `template` with
`executionEnabled: false` (Rundeck refuses to run them). The agent's flow:
`list_jobs(project="_Templates")` → `get_job_definition` → adapt the YAML → `create_job` into a
real project.

## Second backend: AWX ("same skill, two backends")

To prove the pattern isn't Rundeck-specific, **AWX** runs beside Rundeck and is exposed
through a second MCP gateway with the **same tool names**, so the same incident.io skills
drive either backend.

- **AWX itself**: k3d cluster `awx` (k3s-in-Docker) + awx-operator; UI/API at
  `http://localhost:8090` (NodePort 30080 mapped by k3d). Teardown: `k3d cluster delete awx`.
- **Playbooks**: pulled from
  [awx-demo-playbooks](https://github.com/liquidlearner-demo/awx-demo-playbooks) —
  `vendor_status_check.yml` + `service_health_probe.yml`, stdlib-Python-in-Ansible with the
  same DIAGNOSTIC SUMMARY contract. Pods reach the demo services via `host.k3d.internal`.
- **Gateway**: `awx-gateway/` compose service at `http://localhost:8801/mcp`, mirroring
  `list_projects`, `list_jobs`, `get_job`, `get_job_definition`, `run_job_and_wait`,
  `get_execution_output`, `create_job` onto `/api/v2/`. `AWX_TOKEN` comes from `.env`.
  Backend nuance: `create_job` wires a template around an existing playbook — new playbooks
  arrive via git.
- **incident.io hookup**: add `host.docker.internal:8801` to the connector-proxy
  `--forward-dest-allowlist` and add an MCP server with URL
  `http://host.docker.internal:8801/mcp`.
- **Known operator quirk**: the awx-operator's `kube-rbac-proxy` sidecar image is gone from
  gcr.io — patch to `quay.io/brancz/kube-rbac-proxy:v0.15.0` after install.

## Where data lives

| Volume         | Mount                          | Contents                        |
| -------------- | ------------------------------ | ------------------------------- |
| `pgdata`       | Postgres data dir              | Projects, jobs, executions, ACL |
| `rundeck_data` | `/home/rundeck/server/data`    | On-disk server state / key store |
| `rundeck_logs` | `/home/rundeck/var/logs`       | Execution + app logs            |
