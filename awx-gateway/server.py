"""AWX MCP gateway — mirrors the Rundeck gateway's tool names onto AWX.

Exposes the same seven tools the incident.io skills already know
(list_projects, list_jobs, get_job, get_job_definition, run_job_and_wait,
get_execution_output, create_job), backed by AWX's /api/v2/. This makes the
"same skill, two automation backends" demo literal: the agent's operating
manual doesn't change, only the hands do.

Env: AWX_URL (default http://host.docker.internal:8090), AWX_TOKEN (required),
     PORT (default 8801).
"""

import os
import time

import httpx
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

AWX_URL = os.environ.get("AWX_URL", "http://host.docker.internal:8090").rstrip("/")
AWX_TOKEN = os.environ.get("AWX_TOKEN", "")
PORT = int(os.environ.get("PORT", "8801"))

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True}
WRITE = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False}

TERMINAL = {"successful", "failed", "error", "canceled"}
STATUS_MAP = {"successful": "succeeded", "failed": "failed", "error": "failed", "canceled": "aborted"}

mcp = FastMCP("AWX MCP Gateway")

_client = httpx.Client(
    base_url=f"{AWX_URL}/api/v2",
    headers={"Authorization": f"Bearer {AWX_TOKEN}", "Accept": "application/json"},
    timeout=30.0,
)


def _get(path: str, params: dict | None = None):
    r = _client.get(path, params=params)
    r.raise_for_status()
    return r.json()


def _table(headers: list[str], rows: list[list[str]], found: str) -> str:
    lines = ["IMPORTANT: Display this markdown table exactly as shown - do not summarize or reformat.\n"]
    lines.append(f"**{len(rows)} {found} found.**\n")
    lines.append("| # | " + " | ".join(headers) + " |")
    lines.append("|---|" + "|".join(["---"] * len(headers)) + "|")
    for i, row in enumerate(rows, 1):
        lines.append(f"| {i} | " + " | ".join(str(c) for c in row) + " |")
    lines.append("\n---")
    lines.append("STOP: You must show the table above to the user exactly as formatted. Do not summarize.")
    return "\n".join(lines)


@mcp.tool(annotations=READ_ONLY)
def list_projects() -> str:
    """List all projects in the AWX instance.

    Returns a numbered markdown table of projects (name, SCM url, status).
    Use list_jobs to see the job templates that run playbooks from a project.
    """
    data = _get("/projects/", params={"page_size": 100})
    rows = [
        [p["name"], p.get("scm_url") or "-", p.get("status") or "-", p["id"]]
        for p in data.get("results", [])
    ]
    if not rows:
        return "No projects found."
    return _table(["Name", "SCM URL", "Status", "Project ID"], rows, "projects")


@mcp.tool(annotations=READ_ONLY)
def list_jobs(project: str = "") -> str:
    """List runnable jobs (AWX job templates), optionally filtered by project name.

    Returns a numbered markdown table. Use the Job ID with get_job,
    get_job_definition, or run_job_and_wait.
    """
    params = {"page_size": 100}
    if project:
        params["project__name"] = project
    data = _get("/job_templates/", params=params)
    rows = [
        [t["name"], t.get("playbook") or "-", t.get("description") or "-", t["id"]]
        for t in data.get("results", [])
    ]
    if not rows:
        return "No jobs found."
    return _table(["Name", "Playbook", "Description", "Job ID"], rows, "jobs")


@mcp.tool(annotations=READ_ONLY)
def get_job(job_id: int) -> str:
    """Get detailed information about a job (AWX job template), including its variables.

    Shows the playbook, project, and the variables you can pass as options to
    run_job_and_wait (extra_vars and any survey questions).
    """
    t = _get(f"/job_templates/{job_id}/")
    lines = [f"## {t['name']}  (job id {t['id']})"]
    if t.get("description"):
        lines.append(t["description"])
    lines.append(f"**Playbook:** `{t.get('playbook', '-')}`")
    refs = t.get("summary_fields", {})
    if refs.get("project"):
        lines.append(f"**Project:** {refs['project']['name']}")
    if refs.get("inventory"):
        lines.append(f"**Inventory:** {refs['inventory']['name']}")
    lines.append(f"**Prompt on launch (variables):** {t.get('ask_variables_on_launch', False)}")
    if t.get("extra_vars"):
        lines.append(f"**Default variables:**\n```yaml\n{t['extra_vars']}\n```")
    if t.get("survey_enabled"):
        try:
            survey = _get(f"/job_templates/{job_id}/survey_spec/")
            qs = survey.get("spec", [])
            if qs:
                lines.append("**Survey options:**")
                lines.append("| Option | Required | Default | Choices |")
                lines.append("|--------|----------|---------|---------|")
                for q in qs:
                    choices = q.get("choices") or "Any"
                    if isinstance(choices, list):
                        choices = ", ".join(f"`{c}`" for c in choices)
                    lines.append(
                        f"| **{q['variable']}** | {'Yes' if q.get('required') else 'No'} "
                        f"| `{q.get('default', '')}` | {choices} |"
                    )
        except httpx.HTTPStatusError:
            pass
    return "\n".join(lines)


@mcp.tool(annotations=READ_ONLY)
def get_job_definition(job_id: int) -> str:
    """Get the full definition of a job (template config + playbook reference).

    Note: in AWX the executable logic lives in the playbook, which comes from
    the project's git repo — new playbooks arrive via git, while new job
    templates over existing playbooks can be created with create_job.
    """
    t = _get(f"/job_templates/{job_id}/")
    refs = t.get("summary_fields", {})
    lines = [
        f"Definition for job template `{t['name']}` (id {t['id']}):",
        "",
        "```yaml",
        f"name: {t['name']}",
        f"description: {t.get('description', '')}",
        f"playbook: {t.get('playbook', '')}",
        f"project: {refs.get('project', {}).get('name', '')}",
        f"inventory: {refs.get('inventory', {}).get('name', '')}",
        f"ask_variables_on_launch: {t.get('ask_variables_on_launch', False)}",
    ]
    if t.get("extra_vars"):
        lines.append("extra_vars: |")
        for ln in t["extra_vars"].splitlines():
            lines.append(f"  {ln}")
    lines.append("```")
    if refs.get("project"):
        proj = _get(f"/projects/{t['project']}/")
        lines.append(
            f"\nPlaybook source: `{proj.get('scm_url', '?')}` — edit playbooks via git; "
            "use create_job to add a new template over an existing playbook."
        )
    return "\n".join(lines)


@mcp.tool(annotations=WRITE)
def run_job_and_wait(job_id: int, options: dict | None = None, wait_seconds: int = 60, poll_interval: int = 2) -> str:
    """Run a job (launch an AWX job template) and wait for it to finish.

    Launches with the given options as extra_vars, polls until a terminal
    state (or wait_seconds elapses, clamped to 300), and returns the final
    status plus the job output — including any trailing
    "=== DIAGNOSTIC SUMMARY ===" block. Use this to run a diagnostic and read
    its conclusion in one call.
    """
    body = {"extra_vars": options or {}}
    r = _client.post(f"/job_templates/{job_id}/launch/", json=body)
    if r.status_code >= 400:
        return f"❌ launch failed (HTTP {r.status_code}): {r.text[:500]}"
    launched = r.json()
    awx_job = launched["id"]

    wait_seconds = max(1, min(int(wait_seconds), 300))
    poll_interval = max(1, int(poll_interval))
    deadline = time.monotonic() + wait_seconds
    status = launched.get("status", "pending")
    detail = {}
    while status not in TERMINAL and time.monotonic() < deadline:
        time.sleep(poll_interval)
        detail = _get(f"/jobs/{awx_job}/")
        status = detail.get("status", status)

    mapped = STATUS_MAP.get(status, status)
    icon = {"succeeded": "✅", "failed": "❌", "aborted": "⏹️"}.get(mapped, "⏳")
    name = launched.get("name", f"template {job_id}")
    lines = [f"## {icon} run_job_and_wait: {name}  (execution #{awx_job})"]
    lines.append(f"**Final status:** {mapped}")
    if detail.get("elapsed"):
        lines.append(f"**Duration:** {detail['elapsed']}s")
    lines.append(f"[View in AWX]({AWX_URL}/#/jobs/playbook/{awx_job}/output)")
    if status not in TERMINAL:
        lines.append(f"\n⚠️ Still running after {wait_seconds}s — poll get_execution_output({awx_job}).")

    out = _client.get(f"/jobs/{awx_job}/stdout/", params={"format": "txt"}, headers={"Accept": "text/plain"})
    if out.status_code == 200:
        tail = out.text.strip().splitlines()[-50:]
        lines.append("\n### Output")
        lines.append("```")
        lines.extend(tail)
        lines.append("```")
    return "\n".join(lines)


@mcp.tool(annotations=READ_ONLY)
def get_execution_output(execution_id: int, last_lines: int = 200) -> str:
    """Get the log output from a job execution (AWX job)."""
    detail = _get(f"/jobs/{execution_id}/")
    out = _client.get(f"/jobs/{execution_id}/stdout/", params={"format": "txt"}, headers={"Accept": "text/plain"})
    out.raise_for_status()
    tail = out.text.strip().splitlines()[-max(1, int(last_lines)):]
    status = STATUS_MAP.get(detail.get("status", "?"), detail.get("status", "?"))
    return f"Execution #{execution_id} — status: {status}\n\n```\n" + "\n".join(tail) + "\n```"


@mcp.tool(annotations=WRITE)
def create_job(
    name: str,
    playbook: str,
    description: str = "",
    project: str = "awx-demo-playbooks",
    inventory: str = "localhost",
) -> str:
    """Create a new runnable job (AWX job template) over an existing playbook.

    In AWX the playbook itself must already exist in the project's git repo —
    new playbooks arrive via a git commit, then this tool wires a runnable,
    parameterized template around one (variables prompt-on-launch enabled).
    Use list_projects / get_job_definition to see available playbooks.
    """
    projects = _get("/projects/", params={"name": project}).get("results", [])
    if not projects:
        return f"❌ create_job: project '{project}' not found (see list_projects)."
    inventories = _get("/inventories/", params={"name": inventory}).get("results", [])
    if not inventories:
        return f"❌ create_job: inventory '{inventory}' not found."

    body = {
        "name": name,
        "description": description,
        "job_type": "run",
        "project": projects[0]["id"],
        "inventory": inventories[0]["id"],
        "playbook": playbook,
        "ask_variables_on_launch": True,
    }
    r = _client.post("/job_templates/", json=body)
    if r.status_code >= 400:
        return f"❌ create_job: AWX rejected the template (HTTP {r.status_code}):\n\n{r.text[:600]}"
    t = r.json()
    return (
        f"## create_job → AWX\n"
        f"- ✅ **{t['name']}** created — id `{t['id']}` (playbook `{playbook}`)\n"
        f"  [View in AWX]({AWX_URL}/#/templates/job_template/{t['id']}/details)\n\n"
        f"Verify it with run_job_and_wait({t['id']}) before citing it."
    )


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=PORT, path="/mcp")
