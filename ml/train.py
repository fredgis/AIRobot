"""Train a new CPU LSTM candidate from an explicitly selected nominal interval."""

import argparse
import hashlib
import json
import re
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
import onnx
import torch
from onnx import TensorProto, helper, numpy_helper
from torch import nn

from ml.verify import FEATURES, digest, infer, load, sessions


class Autoencoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = nn.LSTM(4, 16, batch_first=True)
        self.decoder = nn.LSTM(16, 16, batch_first=True)
        self.project = nn.Linear(16, 4)

    def forward(self, values):
        _, (hidden, _) = self.encoder(values)
        repeated = hidden[-1].unsqueeze(1).repeat(1, 60, 1)
        return self.project(self.decoder(repeated)[0])


def export_scaler(path, mean, scale):
    graph = helper.make_graph(
        [
            helper.make_node("Sub", ["input", "mean"], ["centered"]),
            helper.make_node("Div", ["centered", "scale"], ["normalized"]),
            helper.make_node("Cast", ["normalized"], ["output"], to=TensorProto.FLOAT),
        ],
        "AIRobotStandardizer",
        [helper.make_tensor_value_info("input", TensorProto.DOUBLE, [60, 4])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [60, 4])],
        [numpy_helper.from_array(mean, "mean"), numpy_helper.from_array(scale, "scale")],
    )
    scaler = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    onnx.checker.check_model(scaler)
    onnx.save(scaler, path)


def nominal(events, robot, start, end):
    if not start.endswith("Z") or not end.endswith("Z"):
        raise ValueError("Use UTC ISO 8601 boundaries ending in Z")
    start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
    selected = {}
    for event in events:
        ts = datetime.fromisoformat(event["windowStart"])
        if event["robotId"] == robot and start <= ts < end:
            if ts in selected and selected[ts] != event["samples"]:
                raise ValueError(f"Conflicting readings at {ts}")
            selected[ts] = event["samples"]
    data = np.asarray([selected[t] for t in sorted(selected)], dtype=np.float64)
    if len(data) < 20 or data.shape[1:] != (60, 4) or not np.isfinite(data).all():
        raise ValueError("Select at least 20 complete nominal windows from one robot")
    return data


def fit(data, epochs, folder):
    torch.set_num_threads(1)
    torch.manual_seed(42)
    split = int(len(data) * 0.8)
    mean, scale = data[:split].mean(axis=(0, 1)), data[:split].std(axis=(0, 1))
    if np.any(scale == 0):
        raise ValueError("A training signal is constant; check the source")
    x = torch.from_numpy(((data - mean) / scale).astype(np.float32))
    model = Autoencoder()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.005)
    for _ in range(epochs):
        for batch in x[:split].split(32):
            optimizer.zero_grad()
            loss = nn.functional.l1_loss(model(batch), batch)
            loss.backward()
            optimizer.step()

    model.eval()
    export_scaler(folder / "pipeline_std.onnx", mean, scale)
    with torch.inference_mode():
        torch.onnx.export(
            model,
            x[:1],
            folder / "model_final.onnx",
            input_names=["signals"],
            output_names=["reconstruction"],
            opset_version=17,
            dynamo=False,
        )
        predicted = model(x[split:]).numpy()
    onnx.checker.check_model(str(folder / "model_final.onnx"))
    pair = sessions(folder)
    errors = []
    for i, row in enumerate(data[split:]):
        normalized, reconstructed = infer(pair, row)
        np.testing.assert_allclose(normalized, x[split + i].numpy(), atol=1e-6)
        np.testing.assert_allclose(reconstructed, predicted[i], rtol=1e-4, atol=1e-5)
        errors.append(float(np.abs(normalized - reconstructed).mean(dtype=np.float64)))
    return float(np.quantile(errors, 0.99))


def train(data, version, output, epochs=10):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", version) or epochs < 1:
        raise ValueError("Use a lowercase version slug and positive epoch count")
    recipe = {
        "inputSha256": hashlib.sha256(data.astype("<f8").tobytes()).hexdigest(),
        "recipe": "lstm16-mae-v1",
        "epochs": epochs,
        "seed": 42,
        "windows": len(data),
    }
    folder = output / version
    if folder.exists():
        existing = load(folder)
        if existing["version"] != version or json.loads((folder / "training.json").read_bytes()) != recipe:
            raise ValueError("This version already has different inputs. Choose a new version.")
        return existing
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as staging:
        path = Path(staging)
        threshold = fit(data, epochs, path)
        manifest = {
            "version": version,
            "threshold": threshold,
            "features": FEATURES,
            "samples": 60,
            "scalerSha256": digest(path / "pipeline_std.onnx"),
            "modelSha256": digest(path / "model_final.onnx"),
        }
        for filename, payload in [("manifest.json", manifest), ("training.json", recipe)]:
            (path / filename).write_text(
                json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
        load(path)
        path.rename(folder)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, default=Path(".local/windows.jsonl"))
    parser.add_argument("--robot", default="drill-01")
    parser.add_argument("--start", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--out", type=Path, default=Path(".local/candidates"))
    args = parser.parse_args()
    with args.events.open(encoding="utf-8") as stream:
        data = nominal(map(json.loads, stream), args.robot, args.start, args.until)
    print(json.dumps(train(data, args.version, args.out, args.epochs), indent=2))
