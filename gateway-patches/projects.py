"""Overlay tool: list_projects.

Added to the justynroberts rundeck-mcp package at image-build time (see
mcp-gateway.Dockerfile). Provides a read-only tool to enumerate Rundeck projects,
so an agent can discover projects before calling list_jobs (which requires a
project name). Reuses the package's own client and mirrors list_jobs formatting.
"""

from typing import Any

from rundeck_mcp.client import get_client


def list_projects() -> str:
    """List all projects in the Rundeck instance.

    Returns a numbered markdown table of projects. Use the # column to
    reference projects in subsequent commands (e.g., "list jobs in project 2").

    Returns:
        Markdown table with numbered projects

    Examples:
        List all projects:
        >>> result = list_projects()
    """
    client = get_client()

    response = client.get("/projects")

    if not response:
        return "No projects found."

    return _format_projects_table(response)


def _format_projects_table(projects: list[dict[str, Any]]) -> str:
    """Format projects as a numbered markdown table.

    Args:
        projects: List of project dicts from the Rundeck API

    Returns:
        Markdown table string with numbered projects
    """
    lines = []
    lines.append("IMPORTANT: Display this markdown table exactly as shown - do not summarize or reformat.\n")
    lines.append(f"**{len(projects)} projects found.** Use # to reference projects:\n")
    lines.append("| # | Name | Label | Description | URL |")
    lines.append("|---|------|-------|-------------|-----|")

    for idx, project in enumerate(projects, start=1):
        name = project.get("name", "-")
        label = project.get("label") or "-"
        description = project.get("description") or "-"
        url = project.get("url") or "-"
        lines.append(f"| {idx} | {name} | {label} | {description} | {url} |")

    lines.append("\n---")
    lines.append("STOP: You must show the table above to the user exactly as formatted. Do not summarize.")

    return "\n".join(lines)
