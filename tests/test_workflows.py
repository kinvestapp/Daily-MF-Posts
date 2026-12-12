"""Every workflow file must parse; a YAML error silently disables a scheduled job."""
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def test_all_workflows_parse():
    for f in sorted(WF.glob("*.yml")):
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert isinstance(doc, dict) and "jobs" in doc, f.name
        assert (True in doc or "on" in doc), f"{f.name}: no trigger"


def test_clock_targets_accept_workflow_dispatch():
    import json
    cfg = json.loads((WF.parent.parent / "config" / "clock.json").read_text())
    for ev in cfg["events"]:
        doc = yaml.safe_load((WF / ev["workflow"]).read_text(encoding="utf-8"))
        on = doc.get(True, doc.get("on"))
        assert "workflow_dispatch" in on, ev["workflow"]
        inputs = (on["workflow_dispatch"] or {}).get("inputs", {})
        for k in list(ev.get("inputs", {})) + (["scheduled_for"] if ev.get("scheduled_for") else []):
            assert k in inputs, f"{ev['workflow']} lacks input {k}"
