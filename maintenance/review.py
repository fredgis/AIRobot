"""Validate a completed approval and prepare, but never send, its two requests."""

import argparse
import json
import math
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID


def utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("Use an ISO 8601 timestamp ending in Z")
    return datetime.fromisoformat(value)


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def evidence(events, incident_id):
    match = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,47})-([0-9]{12})", incident_id)
    if not match:
        raise ValueError("Invalid incident ID")
    robot, minute = match.groups()
    start = datetime.strptime(minute, "%Y%m%d%H%M").replace(tzinfo=UTC)
    expected = [start + timedelta(minutes=i) for i in range(3)]
    keys = [f"{robot}-{ts:%Y%m%d%H%M}" for ts in expected]
    found = {}
    for event in events:
        key = event["eventId"]
        if key not in keys:
            continue
        if key in found and found[key] != event:
            raise ValueError(f"Conflicting copies of {key}")
        found[key] = event
    if len(found) != len(keys):
        raise ValueError("Missing one or more trigger windows")
    windows = [found[key] for key in keys]
    for i, event in enumerate(windows):
        samples = event["samples"]
        if not (
            event["schemaVersion"] == 1
            and event["robotId"] == robot
            and event["episodeId"] == incident_id
            and utc(event["windowStart"]) == expected[i]
            and event["streak"] == i + 1
            and event["modelVersion"] == windows[0]["modelVersion"]
            and event["modelVersion"]
            and event["threshold"] == windows[0]["threshold"]
            and finite(event["score"])
            and finite(event["threshold"])
            and event["score"] >= event["threshold"] > 0
            and len(samples) == 60
            and all(len(r) == 4 and all(map(finite, r)) for r in samples)
        ):
            raise ValueError(f"Invalid evidence for {keys[i]}")
    return windows


def validate_responses(asset, responses, earliest):
    required = {asset["plantApprover"]}
    if type(asset["critical"]) is not bool:
        raise ValueError("Asset criticality must be explicit")
    if asset["critical"]:
        required.add(asset["manufacturerApprover"])
        if len(required) != 2:
            raise ValueError("Critical assets require two distinct approvers")
    if not all(isinstance(actor, str) and actor.strip() for actor in required):
        raise ValueError("Missing approver identity")

    votes = {}
    for response in responses:
        actor = response["actor"]
        if actor not in required or actor in votes:
            raise ValueError("Unexpected or duplicate approver")
        if type(response["approved"]) is not bool or utc(response["at"]) < earliest:
            raise ValueError("Invalid decision or decision predating the evidence")
        votes[actor] = response
    approved = all(v["approved"] for v in votes.values())
    if approved and votes.keys() != required:
        raise ValueError("Awaiting required approval; no request prepared")
    return approved, [votes[k] for k in sorted(votes)]


def prepare(events, assets, decision):
    incident_id = decision["incidentId"]
    windows = evidence(events, incident_id)
    robot = windows[0]["robotId"]
    asset = assets[robot]
    earliest = utc(windows[-1]["windowStart"]) + timedelta(minutes=1)
    approved, votes = validate_responses(asset, decision["responses"], earliest)
    outcome = "approved" if approved else "rejected"
    audit = {
        "incidentId": incident_id,
        "outcome": outcome,
        "critical": asset["critical"],
        "responses": votes,
        "windows": windows,
    }
    result = {
        "archive": {
            "method": "PUT",
            "blobName": f"decisions/{incident_id}.json",
            "headers": {"If-None-Match": "*", "x-ms-blob-type": "BlockBlob"},
            "body": audit,
        },
        "workOrder": None,
    }
    if approved:
        result["workOrder"] = {
            "method": "PATCH",
            "path": f"/api/data/v9.2/msdyn_workorders(air_incidentid='{incident_id}')",
            "headers": {"If-None-Match": "*", "Content-Type": "application/json"},
            "body": {
                "msdyn_serviceaccount@odata.bind": f"/accounts({UUID(asset['serviceAccount'])})",
                "msdyn_workordertype@odata.bind": f"/msdyn_workordertypes({UUID(asset['workOrderType'])})",
                "msdyn_pricelist@odata.bind": f"/pricelevels({UUID(asset['priceList'])})",
                "msdyn_systemstatus": 690970000,
                "msdyn_instructions": f"Inspect {robot}. AIRobot incident: {incident_id}.",
            },
        }
    return result


def record(directory, plan):
    """Publish one complete file atomically, even if two reviewers finish together."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (plan["archive"]["body"]["incidentId"] + ".json")
    data = (json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
    try:
        os.link(temp.name, target)
        return "created"
    except FileExistsError:
        if target.read_bytes() != data:
            raise ValueError(f"A different decision already exists at {target}") from None
        return "unchanged"
    finally:
        Path(temp.name).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decision", type=Path)
    parser.add_argument("--events", type=Path, default=Path(".local/windows.jsonl"))
    parser.add_argument("--assets", type=Path, default=Path("data/samples/assets.json"))
    parser.add_argument("--out", type=Path, default=Path(".local/reviews"))
    args = parser.parse_args()
    try:
        decision = json.loads(args.decision.read_text(encoding="utf-8"))
        assets = json.loads(args.assets.read_text(encoding="utf-8"))
        with args.events.open(encoding="utf-8") as events:
            plan = prepare(map(json.loads, events), assets, decision)
        state = record(args.out, plan)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"{decision['incidentId']}: {plan['archive']['body']['outcome']}, {state}. No requests sent.")


if __name__ == "__main__":
    main()
