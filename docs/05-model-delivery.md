# 05. Model evaluation and delivery

[Maintenance](04-maintenance.md) · [All guides](README.md) · [Operations](OPERATIONS.md)

The repository keeps the original two ONNX files so you can reproduce the original detector before changing it. The Python trainer builds a smaller candidate. It does not recreate the original network's weights. The interface between a model and a gateway stays the same.

## Check the shipped pair

Run the [local replay](INSTALLATION.md#run-the-reference-case) and activate a Python 3.12 virtual environment. From the repository root:

```console
python -m pip install -r ml/inference.txt
python -m ml.verify
```

The [Python reference](../ml/verify.py) verifies both file digests, loads each model once and independently reconstructs all 576 windows. It compares mean absolute error with the C# result using relative tolerance `1e-4` and absolute tolerance `1e-5`. A different decision at the threshold fails the check even when the numbers fall within tolerance.

## Join feedback without counting the same fault twice

Open [ReviewAndTrain.ipynb](../fabric/notebooks/ReviewAndTrain.ipynb) in Jupyter from the repository root or its notebook directory. With the default parameters it reads `.local/windows.jsonl` and [one fictional service report](../samples/feedback.jsonl). It needs no Fabric session. The expected summary is:

```text
{'confirmed': 1, 'falseAlarm': 0, 'unreviewed': 0}
```

The join uses the episode ID of the **third** high window. Sixty-seven high windows in one sustained run still represent one review. If the same report arrives twice, count it once. If reports for one key disagree, stop and resolve the discrepancy. Missing reports are `unreviewed`; they do not prove the drill ran normally.

For a later Fabric run:

1. Attach a lakehouse with a shortcut to the Eventhouse window table and a Dataverse shortcut to the work orders. Match the notebook's `WINDOW_TABLE` and `REPORT_TABLE` parameters to their catalog names. Use a UTC Spark session.
2. Put the repository's `ml` package under `Files/airobot/ml` on the default lakehouse. Prepare compatible versions of the training dependencies in a reviewed Fabric environment. Do not upload local authentication files.
3. Set `USE_ONELAKE=True`, choose a robot and a bounded UTC interval, and keep `TRAIN=False` and `TRACK=False` while checking the results. The notebook stops at more than 5,000 input rows to protect the driver. Shorten the interval instead of silently sampling.
4. Inspect the service findings and operating conditions. For a candidate, choose a period a process engineer has independently confirmed as nominal. Set `NOMINAL_UNTIL`, `VERSION` and `EPOCHS`. `TRAIN=True` writes a candidate in scratch space only.
5. Only after authorization, `TRACK=True` in a Fabric training run logs metrics, parameters and ONNX artifacts in `AIRobotCandidates`. Repeating a finished version with matching artifacts skips a new run. Use a single writer per version. A lookup followed by a log operation is not a distributed lock.

## Train a candidate locally

This small example exercises the export pipeline on the first 90 minutes of the simulated recording. Two epochs are enough to test packaging, not to validate a model for production.

```console
python -m pip install -r ml/requirements.txt
python -m ml.train --robot drill-01 --start 2010-01-01T00:00:00Z --until 2010-01-01T01:30:00Z --version trial-v1 --epochs 2
```

[train.py](../ml/train.py) sorts the selected observations by minute and rejects conflicting duplicates. It fits a scaler and a 16-unit LSTM encoder/decoder on the first 80% of those windows. It estimates a provisional 99th percentile error threshold on the remaining 20%. It checks the exported scaler and network against PyTorch before making the candidate directory visible.

The output in `.local/candidates/trial-v1` contains `pipeline_std.onnx`, `model_final.onnx`, `manifest.json` and `training.json`. The last file records the training data digest, recipe, window count, seed and epoch count. The trainer reuses a matching candidate. Changed inputs or settings require a new version. Keep training sources and model files under version control appropriate to their sensitivity.

## Run both runtimes against the candidate

Use a new replay directory. The original window IDs are immutable within their existing database.

```powershell
$env:AIROBOT_MODELS = '.local\candidates\trial-v1'
$env:AIROBOT_DEMO_DIR = '.local\candidate-replay'
dotnet run -c Release --project src\AIRobot --no-build -- replay
python -m ml.verify --models $env:AIROBOT_MODELS --events .local\candidate-replay\windows.jsonl
Remove-Item Env:AIROBOT_MODELS, Env:AIROBOT_DEMO_DIR
```

```bash
AIROBOT_MODELS=.local/candidates/trial-v1 AIROBOT_DEMO_DIR=.local/candidate-replay dotnet run -c Release --project src/AIRobot --no-build -- replay
python -m ml.verify --models .local/candidates/trial-v1 --events .local/candidate-replay/windows.jsonl
```

Evaluate candidate and baseline on an independent period. Compare false alarms per operating hour, missed confirmed failures and time between alert and intervention. Include repairs that **never generated an alert**. Work orders created only by the previous model cannot establish recall. The single simulated incident cannot establish field accuracy.

## Release gate

The [verification workflow](../.github/workflows/verify.yml) runs tests and builds a local image. It has no publishing step or deployment credentials. A model release is a separate decision:

1. Review the training evidence, version, feature order and threshold as a single change. Update the bundled pair and manifest together. Retain the previous known-good image digest.
2. In a later authorized release, publish the reviewed image to Azure Container Registry, verify its digest and reference that digest in the site manifest. Never use a floating tag for a rollout.
3. Have Flux reconcile the approved desired state on a pilot Arc-enabled cluster. The cluster pulls the image; the cloud does not connect to the controller. Keep the existing volume and MQTT client ID.
4. Check backlog, trigger counts and technician feedback before widening the rollout. To roll back, restore the previous digest in Git. Do not delete the journal or replay old IDs with the new model.

References: [Fabric ML models and MLflow](https://learn.microsoft.com/fabric/data-science/machine-learning-model) · [Azure Arc GitOps with Flux](https://learn.microsoft.com/azure/azure-arc/kubernetes/tutorial-gitops-flux2-ci-cd).
