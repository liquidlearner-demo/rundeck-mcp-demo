"""Overlay tools for the incident.io investigation agent.

Added to the justynroberts rundeck-mcp package at image-build time (see
mcp-gateway.Dockerfile). Reuses the package's own client and helpers; no client
or model changes.

- run_job_and_wait  (write) : run a job, wait for it to finish, return final output
- get_execution_state (read): per-step / per-node state for an execution
- abort_execution   (write) : stop a running execution
"""

import time
from typing import Any

from rundeck_mcp.client import get_client
from rundeck_mcp.models import JobRunRequest
from rundeck_mcp.tools.executions import get_execution, get_execution_output
from rundeck_mcp.tools.jobs import (
    _format_validation_error,
    _parse_job,
    _parse_run_response,
)
from rundeck_mcp.utils import validate_job_options

_TERMINAL = {"succeeded", "failed", "aborted", "timedout"}
_STATUS_ICON = {"succeeded": "✅", "failed": "❌", "aborted": "⏹️", "timedout": "⏱️"}


def run_job_and_wait(
    job_id: str,
    request: JobRunRequest | None = None,
    *,
    wait_seconds: int = 60,
    poll_interval: int = 2,
) -> str:
    """Run a Rundeck job and wait for it to finish, returning the final result.

    Unlike run_job (which returns immediately with status "running"), this runs the
    job, polls until it reaches a terminal state (or wait_seconds elapses), and returns
    the final status plus the execution log — including any trailing
    "=== DIAGNOSTIC SUMMARY ===" block. Use this to run a diagnostic and read its
    conclusion in a single call.

    Args:
        job_id: The job UUID to execute.
        request: Optional execution parameters, e.g. JobRunRequest(options={"service": "gateway"}).
        wait_seconds: Max seconds to wait for completion (clamped to 1-300; default 60).
        poll_interval: Seconds between status polls (default 2).

    Returns:
        Markdown with final status, duration, Rundeck permalink, and the log output.

    Examples:
        >>> run_job_and_wait("abc-123", JobRunRequest(options={"service": "gateway"}))
    """
    client = get_client()

    # Validate options up front (mirrors run_job), but execute directly (no confirm step).
    job_response = client.get(f"/job/{job_id}")
    if isinstance(job_response, list):
        if not job_response:
            raise ValueError("Job not found")
        job_response = job_response[0]

    provided_options = request.options if request else None
    is_valid, errors = validate_job_options(job_response.get("options"), provided_options)
    if not is_valid:
        return _format_validation_error(_parse_job(job_response), errors, provided_options)

    body = request.to_request_body() if request else {}
    run = _parse_run_response(client.post(f"/job/{job_id}/run", json=body))
    exec_id = run.id

    wait_seconds = max(1, min(int(wait_seconds), 300))
    poll_interval = max(1, int(poll_interval))
    deadline = time.monotonic() + wait_seconds

    execution = get_execution(exec_id)
    while execution.status not in _TERMINAL and time.monotonic() < deadline:
        time.sleep(poll_interval)
        execution = get_execution(exec_id)

    status = execution.status
    job_name = run.job.name if run.job else job_id

    lines = [f"## {_STATUS_ICON.get(status, '⏳')} run_job_and_wait: {job_name}  (execution #{exec_id})"]
    lines.append(f"**Final status:** {status}")
    if execution.duration_seconds is not None:
        lines.append(f"**Duration:** {execution.duration_seconds:.1f}s")
    if run.permalink:
        lines.append(f"[View in Rundeck]({run.permalink})")
    if status not in _TERMINAL:
        lines.append(
            f"\n⚠️ Still running after {wait_seconds}s — poll get_execution_output({exec_id}) for the rest."
        )

    output = get_execution_output(exec_id, last_lines=50)
    lines.append("\n### Output")
    lines.append("```")
    lines.extend(entry.log for entry in output.entries)
    lines.append("```")
    return "\n".join(lines)


def get_execution_state(execution_id: int) -> str:
    """Get the per-step and per-node state of an execution.

    Exposes Rundeck's /execution/{id}/state — the overall state plus each workflow
    step's status and duration, and per-node states. Use to pinpoint which step of a
    multi-step run failed (get_execution gives only the overall status;
    get_execution_output gives the logs).

    Args:
        execution_id: The execution ID.

    Returns:
        Markdown summary of the execution's step/node state.
    """
    client = get_client()
    state = client.get(f"/execution/{execution_id}/state")

    def _dur(ms: Any) -> str:
        return f"{ms / 1000:.1f}s" if isinstance(ms, (int, float)) else "-"

    lines = [f"## Execution #{execution_id} state: {state.get('executionState', '?')}"]
    lines.append(f"**Completed:** {state.get('completed')}")

    steps = state.get("steps") or []
    if steps:
        lines.append("\n| Step | State | Duration |")
        lines.append("|------|-------|----------|")
        for step in steps:
            ctx = step.get("stepctx", step.get("id", "?"))
            lines.append(f"| {ctx} | {step.get('executionState', '?')} | {_dur(step.get('duration'))} |")

    nodes = state.get("nodes") or {}
    if nodes:
        lines.append("\n**Per-node:**")
        for node, node_steps in nodes.items():
            if isinstance(node_steps, list):
                states = ", ".join(sorted({ns.get("executionState", "?") for ns in node_steps}))
            else:
                states = "?"
            lines.append(f"- {node}: {states}")

    return "\n".join(lines)


def abort_execution(execution_id: int) -> str:
    """Abort (stop) a running Rundeck execution.

    Sends POST /execution/{id}/abort. Only affects executions that are still running;
    for an already-finished execution Rundeck reports the abort as failed and returns
    the final status.

    Args:
        execution_id: The execution ID to abort.

    Returns:
        Markdown with the abort result and resulting execution status.
    """
    client = get_client()
    response = client.post(f"/execution/{execution_id}/abort")

    abort = response.get("abort", {}) if isinstance(response, dict) else {}
    execution = response.get("execution", {}) if isinstance(response, dict) else {}

    lines = [f"## Abort requested for execution #{execution_id}"]
    lines.append(f"**Abort status:** {abort.get('status', '?')}")
    lines.append(f"**Execution status:** {execution.get('status', '?')}")
    if abort.get("reason"):
        lines.append(f"**Reason:** {abort['reason']}")
    return "\n".join(lines)
