# incident.io MCP connector (AWX) — "Additional context" blurb

Paste the block below into the **AWX** MCP server's Additional context field in incident.io
(Server URL `http://host.docker.internal:8801/mcp`). The full operating manual is the
`awx-diagnostics` / `awx-job-authoring` plugin skills.

---

Ansible automation via AWX. Diagnostic playbooks run as job templates in the
`awx-demo-playbooks` project — `list_jobs` to discover them, `get_job` for each template's
variables (options are passed as extra_vars). Prefer `run_job_and_wait` (returns final output
in one call). Every diagnostic ends with a `=== DIAGNOSTIC SUMMARY ===` block inside the report
task's output — that is the authoritative conclusion (Ansible's `failed=0` recap only means the
check ran). Don't repeat `vendor-status-check` here if it already ran on the Rundeck backend
this incident. Authoring: new playbooks arrive via reviewed git changes to
liquidlearner-demo/awx-demo-playbooks; `create_job` wires a runnable template around an
existing playbook — propose and get human approval before creating.
