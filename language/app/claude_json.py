"""One question to Claude, one structured answer: `claude -p` with a JSON Schema (Claude Code's --json-schema).

Used by the Deutsch hub for what needs judgement rather than a key: checking a free answer, feedback on writing,
fresh practice items, graded readers, and the debrief after a speaking session. No tools, no conversation: each
call is a new process that answers once, with its own system prompt.
"""

import json
import os
import shutil
import subprocess

CLAUDE = shutil.which("claude")
ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1"}


def ask(prompt, schema, system, model="sonnet", timeout=180, cwd=None, effort=None, tools=(), allow=(), deny=()):
    """The structured answer (a dict matching `schema`) to `prompt`. Raises RuntimeError when Claude can't answer.
    tools: the tools it may use (none by default), each call allowed by a rule in `allow` (e.g. "Read(//folder/**)")
    unless a rule in `deny` refuses it (a deny wins over an allow: Teacher mode's private plan, agentic.deny_rules)."""
    if not CLAUDE:
        raise RuntimeError("The `claude` CLI was not found on PATH. Install Claude Code and run `claude` once to log in.")
    cmd = [CLAUDE, "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
           "--system-prompt", system, "--tools", ",".join(tools), "--strict-mcp-config", "--permission-mode", "dontAsk"]
    if allow:
        cmd += ["--allowedTools", ",".join(allow)]
    if deny:
        cmd += ["--disallowedTools", ",".join(deny)]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    try:
        done = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout,
                              cwd=cwd or os.path.expanduser("~"), env={**os.environ, **ENV})
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude took too long to answer. Try again.")
    try:
        out = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError("Claude didn't answer: " + (done.stderr or done.stdout or f"exit code {done.returncode}").strip()[-400:])
    if out.get("is_error") or not isinstance(out.get("structured_output"), dict):
        raise RuntimeError("Claude couldn't answer: " + str(out.get("result") or out.get("subtype") or "no structured answer")[:400])
    return out["structured_output"]
