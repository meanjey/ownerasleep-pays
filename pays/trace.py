"""Audit trace: one JSONL event stream per run, plus a Markdown digest.

Every decision the agent makes — firewall verdicts, cage checks, payments,
refusals — is appended here with a timestamp, so a run can be replayed and
audited after the fact. The trace is the demo: if it isn't in the trace,
it didn't happen.
"""

from __future__ import annotations

import json
import os
import time


class Trace:
    def __init__(self, trace_dir: str, run_id: str):
        self.run_id = run_id
        self.path = os.path.join(trace_dir, f"run-{run_id}.jsonl")
        self.md_path = os.path.join(trace_dir, f"run-{run_id}.md")
        os.makedirs(trace_dir, exist_ok=True)
        self.events: list[dict] = []
        self._fh = open(self.path, "a", encoding="utf-8")

    def emit(self, kind: str, **fields) -> dict:
        event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "run": self.run_id, "kind": kind, **fields}
        self.events.append(event)
        self._fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._fh.flush()
        return event

    def close(self) -> str:
        self._fh.close()
        lines = [f"# Run {self.run_id}", ""]
        for e in self.events:
            detail = " · ".join(f"{k}={v}" for k, v in e.items()
                                 if k not in ("ts", "run", "kind"))
            lines.append(f"- `{e['ts']}` **{e['kind']}** {detail}")
        with open(self.md_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        return self.md_path
