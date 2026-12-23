"""Exercise the built gateway and review artifacts without any cloud connection."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import nbformat
import yaml
from jsonschema import Draft202012Validator

from maintenance.review import prepare, record
from ml.verify import compare
from tools.plan import ROOT, render, write


def check_replay(folder):
    env = os.environ | {"AIROBOT_DEMO_DIR": str(folder), "AIROBOT_MODELS": str(ROOT / "models")}
    gateway = ["dotnet", "run", "-c", "Release", "--project", "src/AIRobot", "--no-build", "--"]

    def run(*args):
        return subprocess.check_output(gateway + list(args), env=env, cwd=ROOT, text=True)

    validators = {}
    for item in (ROOT / "contracts").glob("*.schema.json"):
        schema = json.loads(item.read_bytes())
        Draft202012Validator.check_schema(schema)
        validators[item.name.split(".")[0]] = Draft202012Validator(
            schema, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
    messages = run("simulate").splitlines()
    assert len(messages) == 34560
    for line in messages:
        validators["reading"].validate(json.loads(line))

    print(run("replay").strip())
    snapshots = {p.name: p.read_bytes() for p in folder.glob("*.jsonl")}
    modified = {p.name: p.stat().st_mtime_ns for p in folder.glob("*.jsonl")}
    again = run("replay")
    assert "(0 new)" in again, again
    print(again.strip())
    assert snapshots == {p.name: p.read_bytes() for p in folder.glob("*.jsonl")}
    assert modified == {p.name: p.stat().st_mtime_ns for p in folder.glob("*.jsonl")}
    windows = [json.loads(line) for line in snapshots["windows.jsonl"].splitlines()]
    assert len(windows) == len({w["eventId"] for w in windows}) == 576
    for window in windows:
        validators["window"].validate(window)
    print(f"ONNX parity: {compare(ROOT / 'models', windows)} windows")
    (incident,) = [json.loads(line) for line in snapshots["incidents.jsonl"].splitlines()]
    validators["incident"].validate(incident)
    decision = json.loads((ROOT / "data/samples/approve.json").read_bytes())
    assert incident["incidentId"] == decision["incidentId"]
    plan = prepare(windows, json.loads((ROOT / "data/samples/assets.json").read_bytes()), decision)
    assert plan["archive"]["body"]["windows"][-1]["eventId"] == incident["eventId"]
    assert record(folder / "reviews", plan) == "created"
    assert record(folder / "reviews", plan) == "unchanged"
    print(f"One immutable review plan for {incident['incidentId']}")


def check_templates(folder):
    plan = render(json.loads((ROOT / "infra/example.json").read_bytes()))
    write(plan, folder)
    assert not write(plan, folder)
    pvc, deployment = yaml.safe_load_all(plan["gateway.yaml"])
    pod = deployment["spec"]["template"]["spec"]
    assert pvc["metadata"]["name"] == pod["volumes"][0]["persistentVolumeClaim"]["claimName"]
    assert "${" not in plan["gateway.yaml"] and "${" not in plan["eventstream.json"]
    table = json.loads(plan["eventstream.json"])["destinations"][0]["properties"]["tableName"]
    assert f".create-merge table {table} (" in plan["schema.kql"]
    mapping = json.loads("".join(re.findall(r"^'(.+)'$", plan["schema.kql"], re.MULTILINE)))
    schema = json.loads((ROOT / "contracts/window.schema.json").read_bytes())
    assert {x["column"]: x["Properties"]["Path"] for x in mapping} == {
        k: "$." + k for k in schema["required"]
    }
    for path in (ROOT / "fabric/notebooks").glob("*.ipynb"):
        notebook = nbformat.read(path, as_version=4)
        nbformat.validate(notebook)
        for cell in notebook.cells:
            if cell.cell_type == "code":
                assert cell.execution_count is None and not cell.outputs, path
                compile(cell.source, path.name, "exec")
    for path in [ROOT / "README.md", *(ROOT / "docs").rglob("*.md")]:
        for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
            if target.startswith(("https://", "#")):
                continue
            file = (path.parent / target.split("#")[0]).resolve()
            assert file.is_relative_to(ROOT) and file.exists(), (path, target)
    print("Gateway, Fabric definition, schema mapping, notebooks and documentation links agree.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the validation checks are enabled.")
    with tempfile.TemporaryDirectory() as scratch:
        check_replay(Path(scratch))
        check_templates(Path(scratch) / "plan")
