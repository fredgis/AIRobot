# AIRobot 2027 documentation

If you've just cloned the repo, [run the recording](INSTALLATION.md) first. You'll get a file for every decision and a line for every minute of drilling. You can inspect both without an Azure account.

## Follow one incident

The numbers below match the [drawing](ARCHITECTURE.md). Look for `drill-01` in the sensor data and `drill-01-201001010216` in the service records.

| Module | Question | Artifact to inspect |
| --- | --- | --- |
| [01. Factory](01-factory.md) | Which four signals did the controller send? | [Recording](../data/drilling.csv) and [OPC UA example](../data/samples/opcua.json) |
| [02. Edge inference](02-edge.md) | Did the gateway have enough samples to score a minute? | [Window store](../src/AIRobot/Edge/WindowStore.cs) and [model manifest](../models/manifest.json) |
| [03. Microsoft Fabric](03-fabric.md) | Which deviations lasted long enough to warrant a review? | [Eventstream](../fabric/eventstream/eventstream.json) and [KQL](../fabric/eventhouse/schema.kql) |
| [04. Maintenance](04-maintenance.md) | Who approved the request, and how do we avoid dispatching twice? | [Approval processor](../maintenance/review.py) and [sample votes](../data/samples/approve.json) |
| [05. Model delivery](05-model-delivery.md) | Did the technician confirm a fault? Would a new model have helped? | [Review and training notebook](../fabric/notebooks/ReviewAndTrain.ipynb) and [candidate trainer](../ml/train.py) |

## Prepare for a site review

| Task | Guide |
| --- | --- |
| Decide where each responsibility belongs | [Architecture, trust and replay guarantees](ARCHITECTURE.md) |
| Inspect the cockpit before connecting a site | [Local and Online modes](INSTALLATION.md#local-console) |
| Report a reproducible problem | [GitHub issues](https://github.com/fredgis/AIRobot/issues/new) |
| Compare the current design with the 2020 project | [Migration notes](MIGRATION.md) |
| Check identities, certificates and data access | [Security](SECURITY.md) |
| Review the cloud prerequisites and the order of operations | [Installation: site prerequisites](INSTALLATION.md#site-prerequisites) |
| Trace missing data, reconcile delayed incidents or roll back a model | [Operations](OPERATIONS.md) |
| Change the project or its diagrams | [Contributing](CONTRIBUTING.md) and [attribution](NOTICES.md) |

[Repository home](../README.md) · [Editable architecture](diagrams/AIRobot-2027.drawio) · [MIT license](../LICENSE)
