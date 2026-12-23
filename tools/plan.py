"""Render the review bundle locally. No cloud SDK, credentials or apply command."""

import argparse
import base64
import json
import re
from pathlib import Path
from string import Template
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]


def check(settings):
    for field in ("workspaceId", "kqlDatabaseId"):
        if str(UUID(settings[field])) != settings[field]:
            raise ValueError(f"Use a canonical GUID for {field}")
    if settings["workspaceId"] == settings["kqlDatabaseId"]:
        raise ValueError("The workspace and KQL database are different items")
    patterns = {
        "kqlDatabaseName": r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,127}",
        "brokerHost": r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}",
        "clientId": r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}",
        "gatewayImage": r"[a-z0-9.-]+/[a-z0-9._/-]+@sha256:[a-f0-9]{64}",
    }
    for field, pattern in patterns.items():
        if not re.fullmatch(pattern, settings[field]):
            raise ValueError(f"Invalid {field}; images must be pinned by digest")
    if set(settings) != set(patterns) | {"workspaceId", "kqlDatabaseId"}:
        raise ValueError("Only the documented non-secret settings are accepted")


def render(settings):
    check(settings)

    def source(path):
        return (ROOT / path).read_text(encoding="utf-8")

    parts = []
    artifacts = {}
    for name in ("eventstream.json", "eventstreamProperties.json"):
        text = Template(source("fabric/eventstream/" + name)).substitute(settings)
        json.loads(text)
        artifacts[name] = text
        parts.append(
            {"path": name, "payload": base64.b64encode(text.encode()).decode(), "payloadType": "InlineBase64"}
        )
    artifacts["definition.json"] = json.dumps({"definition": {"parts": parts}}, indent=2) + "\n"
    artifacts["gateway.yaml"] = Template(source("infra/edge/gateway.yaml")).substitute(settings)
    artifacts["schema.kql"] = ".execute database script with (ThrowOnErrors=true) <|\n" + source(
        "fabric/eventhouse/schema.kql"
    )
    return artifacts


def write(artifacts, directory):
    directory.mkdir(parents=True, exist_ok=True)
    changed = []
    for name, content in artifacts.items():
        path = directory / name
        if not path.exists() or path.read_bytes() != content.encode():
            path.write_bytes(content.encode())
            changed.append(name)
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "infra/example.json")
    parser.add_argument("--out", type=Path, default=ROOT / ".local/plan")
    args = parser.parse_args()
    try:
        plan = render(json.loads(args.config.read_text(encoding="utf-8")))
        changed = write(plan, args.out)
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(f"{len(plan)} files, {len(changed)} changed in {args.out}. Nothing deployed.")
