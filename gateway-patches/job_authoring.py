"""Overlay tools for job authoring (PIR workflow).

Added to the justynroberts rundeck-mcp package at image-build time (see
mcp-gateway.Dockerfile). Lets an agent codify new runbooks — e.g. during a
post-incident review, turning "the diagnostic we wish we'd had" into a job.

- get_job_definition (read) : export a job's full executable YAML (use as template)
- create_job        (write) : import a job-definition YAML into a project

Both use the package client's underlying httpx session directly because the
import endpoint needs a raw application/yaml body and the export endpoint needs
an application/yaml Accept header — neither of which client.get/post support.
"""

from typing import Any

from rundeck_mcp.client import get_client


def get_job_definition(job_id: str) -> str:
    """Get the full executable YAML definition of a job.

    Unlike get_job (which shows a summary table), this returns the complete
    job-definition YAML — workflow steps, scripts, options, schedules — exactly as
    Rundeck stores it. Use it to read an existing job as a template: edit the YAML
    (change name/description/script, and remove or blank the `id`/`uuid` fields),
    then pass it to create_job to create a variant.

    Args:
        job_id: The job UUID to export.

    Returns:
        The job definition YAML in a fenced code block.
    """
    client = get_client()
    response = client._client.get(
        client._url(f"/job/{job_id}"),
        params={"format": "yaml"},
        headers={"Accept": "application/yaml"},
    )
    response.raise_for_status()

    return (
        f"Full definition for job `{job_id}` — edit and pass to create_job "
        "(remove or blank `id`/`uuid` to create a copy):\n\n"
        f"```yaml\n{response.text.strip()}\n```"
    )


def create_job(project: str, job_yaml: str, dupe_option: str = "create") -> str:
    """Create a Rundeck job from a job-definition YAML (e.g. codify a PIR follow-up).

    Imports the definition into the given project. Rundeck validates it server-side;
    any errors are returned so you can correct the YAML and retry. Use list_projects
    to pick a project and get_job_definition to copy an existing job as a template.

    The YAML must be a LIST of job maps (one job per call is recommended). House
    conventions for diagnostic runbooks:
    - `group: diagnostics`, `tags: 'diagnostic'`, kebab-case `name`, `loglevel: INFO`
    - snake_case options; add `enforced: true` + `values: [...]` for bounded choices
    - read-only scripts that finish in <60s and END with the machine-parseable block:
      `=== DIAGNOSTIC SUMMARY ===` / `result: healthy|unhealthy|error` / `detail: <one line>`

    Minimal skeleton:
        - name: my-diagnostic
          group: diagnostics
          description: What it checks, when to run it, what it returns.
          tags: 'diagnostic'
          loglevel: INFO
          sequence:
            keepgoing: false
            strategy: node-first
            commands:
              - script: |
                  #!/bin/bash
                  echo "..."
                  echo "=== DIAGNOSTIC SUMMARY ==="
                  echo "result: healthy"
                  echo "detail: ..."

    Duplicate handling: Rundeck matches an existing job by the `uuid` in the YAML.
    If the YAML has no uuid, the import always creates a NEW job — even with the
    same name (you can end up with same-named duplicates). To UPDATE an existing
    job: keep its `id`/`uuid` (from get_job_definition) and pass dupe_option="update".
    To create a fresh copy: remove `id`/`uuid` and pick a new `name`.

    Args:
        project: Target project name (see list_projects).
        job_yaml: The job-definition YAML (a list of job maps).
        dupe_option: How to handle a uuid match with an existing job:
            "create" (default — fail rather than overwrite), "update" (overwrite),
            or "skip".

    Returns:
        Markdown report of created/failed/skipped jobs with ids and permalinks.
    """
    if not job_yaml or not job_yaml.strip():
        return "❌ create_job: job_yaml is empty — provide a job-definition YAML (a list of job maps)."
    if dupe_option not in ("create", "update", "skip"):
        return f'❌ create_job: invalid dupe_option "{dupe_option}" — use "create", "update", or "skip".'

    client = get_client()
    response = client._client.post(
        client._url(f"/project/{project}/jobs/import"),
        params={"fileformat": "yaml", "dupeOption": dupe_option},
        content=job_yaml.encode("utf-8"),
        headers={"Content-Type": "application/yaml"},
    )
    if response.status_code >= 400:
        # Surface Rundeck's validation message (e.g. the YAML parse error with a
        # column pointer) so the caller can correct the definition and retry.
        try:
            message = response.json().get("message", response.text)
        except ValueError:
            message = response.text
        return f"❌ create_job: Rundeck rejected the import (HTTP {response.status_code}):\n\n{message}"
    result: dict[str, Any] = response.json()

    succeeded = result.get("succeeded") or []
    failed = result.get("failed") or []
    skipped = result.get("skipped") or []

    lines = [f"## create_job → project `{project}` (dupeOption={dupe_option})"]
    for job in succeeded:
        name = job.get("name", "?")
        group = job.get("group") or ""
        full = f"{group}/{name}" if group else name
        lines.append(f"- ✅ **{full}** created — id `{job.get('id', '?')}`")
        if job.get("permalink"):
            lines.append(f"  [View in Rundeck]({job['permalink']})")
    for job in failed:
        name = job.get("name") or f"entry #{job.get('index', '?')}"
        lines.append(f"- ❌ **{name}** failed: {job.get('error', 'unknown error')}")
    for job in skipped:
        name = job.get("name") or f"entry #{job.get('index', '?')}"
        lines.append(f"- ⏭️ **{name}** skipped: {job.get('error', 'already exists')}")

    if not (succeeded or failed or skipped):
        lines.append("⚠️ Rundeck reported no jobs in the import — check the YAML is a list of job maps.")
    if failed and dupe_option == "create":
        lines.append('\nHint: if the failure is "job already exists", re-run with dupe_option="update" to overwrite.')

    return "\n".join(lines)
