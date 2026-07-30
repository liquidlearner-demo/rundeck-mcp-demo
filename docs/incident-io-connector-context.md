# incident.io MCP connector — "Additional context" blurb

Paste the block below into the Rundeck MCP server's **Additional context** field in
incident.io (it rides along with the tool list; the full operating manual is the
`rundeck-diagnostics` / `rundeck-job-authoring` plugin skills).

---

Rundeck job automation. Approved runbooks live in the `Diagnostics` project — default to
it unless the user names another (demo runbooks are in `diagnostics-demo`). On a new
incident investigation, run `vendor-status-check` (Diagnostics project) FIRST to rule out
an active SaaS vendor outage before forming hypotheses. To run a diagnostic, prefer
`run_job_and_wait` (returns final output in one call); check option schemas first with
`get_job`. Every diagnostic ends with a `=== DIAGNOSTIC SUMMARY ===` block
(`result:` / `detail:`) — that is the authoritative conclusion. To codify a new runbook (e.g. a PIR follow-up): `get_job_definition` on the
closest existing job as a template, draft the YAML, propose it for human approval, then
`create_job` (target `Diagnostics` unless told otherwise). The `_Templates` project holds a library of sample jobs by category
(diagnostics, container/database/storage management, finops, automation) — execution
disabled, read them as authoring examples. Duplicate detection is by `uuid`: strip it to
create a copy, keep it with `dupe_option="update"` to modify. Author diagnostics only —
read-only scripts, never remediation.
