"""Check an exported ONNX pair against the gateway's JSON Lines output."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import onnxruntime as ort

FEATURES = ["drillingTemperature", "drillBitFriction", "drillingSpeed", "liquidCoolingTemperature"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if manifest["features"] != FEATURES or manifest["samples"] != 60 or not manifest["version"]:
        raise ValueError("Invalid model input contract")
    if not math.isfinite(manifest["threshold"]) or manifest["threshold"] <= 0:
        raise ValueError("Invalid threshold")
    for file, key in [("pipeline_std.onnx", "scalerSha256"), ("model_final.onnx", "modelSha256")]:
        if digest(directory / file) != manifest[key]:
            raise ValueError(f"Unexpected {file} contents")
    return manifest


def sessions(directory):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    return [
        ort.InferenceSession(str(directory / name), opts, providers=["CPUExecutionProvider"])
        for name in ("pipeline_std.onnx", "model_final.onnx")
    ]


def infer(pair, samples):
    scaler, network = pair
    data = np.asarray(samples, dtype=np.float64)
    if data.shape != (60, 4) or not np.isfinite(data).all():
        raise ValueError("Expected 60 × 4 finite values")
    x = scaler.run(None, {scaler.get_inputs()[0].name: data})[0]
    y = network.run(None, {network.get_inputs()[0].name: x[None]})[0]
    if x.shape != data.shape or y.shape != (1, 60, 4) or not np.isfinite(y).all():
        raise ValueError("Invalid reconstruction")
    return x, y[0]


def compare(directory, windows):
    manifest = load(directory)
    pair = sessions(directory)
    count = 0
    for event in windows:
        if event["modelVersion"] != manifest["version"] or event["threshold"] != manifest["threshold"]:
            raise ValueError("Replayed version and manifest differ. Use a fresh demo directory.")
        x, y = infer(pair, event["samples"])
        mae = np.abs(x - y).mean(dtype=np.float64)
        if not math.isclose(mae, event["score"], rel_tol=1e-4, abs_tol=1e-5) or (
            (mae >= event["threshold"]) != (event["streak"] > 0)
        ):
            raise ValueError(f"Score or threshold crossing differs at {event['eventId']}")
        count += 1
    if not count:
        raise ValueError("No windows to compare")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--events", type=Path, default=Path(".local/windows.jsonl"))
    args = parser.parse_args()
    with args.events.open(encoding="utf-8") as stream:
        print(f"{compare(args.models, map(json.loads, stream))} windows agree with the Python reference.")
