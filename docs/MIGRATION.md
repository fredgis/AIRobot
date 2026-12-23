# Migrating the 2020 experiment

[All guides](README.md) · [Architecture](ARCHITECTURE.md) · [Installation](INSTALLATION.md)

If you remember the [2020 write-up](https://github.com/fredgis/AIRobot/blob/c92be5fa95cdaac61da31e138f5197b4f48ed03f/README.md), you may remember `PREDICT` in the drawing. The code took a different route. The LSTM needed a sequence of measurements, so we ended up running ONNX in a custom .NET module. AIRobot 2027 still runs those same two model files on the original recording.

Use the [current installation guide](INSTALLATION.md) rather than the old commands, binaries or test credentials.

## What moved

| Original approach | Current implementation or target | Why it changed |
| --- | --- | --- |
| C# simulator with an IoT Hub connection string | [CSV replay and JSON simulator](01-factory.md) | Stable event time and a reproducible fault trace without hardware or a device secret. |
| IoT Edge gateway, SQL Edge streaming job and polling loop | [MQTT, .NET 10 and a SQLite journal](02-edge.md) | Preserve the observation order, isolate robots and recover partial minutes and pending deliveries after a restart. |
| SQL `PREDICT` in the initial drawing | [ONNX Runtime](../src/AIRobot/Edge/OnnxModel.cs) | The original working code already used a custom .NET module for multidimensional input. The new code keeps that design and reuses inference sessions. |
| Randomly named anomaly files and cloud Blob synchronization | One immutable event identity per UTC minute, with the sensor matrix attached | A retry carries the same ID. Reviewers do not have to race a second upload to obtain the evidence. |
| Azure Functions, Event Grid and Cosmos DB | [Fabric Eventstream, Eventhouse and Activator](03-fabric.md), then Dataverse | Separate the analytical record from the operational work order. |
| Private consortium and smart contract | [Authenticated business approvals and immutable storage](04-maintenance.md) | A shared operator can collect decisions and preserve evidence. Organizations requiring independent consensus must retain a separate trust mechanism. |
| Power Apps and a proposed ERP handoff | Field Service mobile, Dataverse and a site-specific inventory integration | Keep scheduling, job status and technician findings with the work order. |
| Training notebook tied to the previous cloud workspace | [Portable candidate training](05-model-delivery.md) and an opt-in Fabric notebook | Compare implementations locally and review the model, scaler and threshold together. |
| Prebuilt Linux executables and a Docker image that downloaded archives | [Multi-stage Dockerfile](../infra/edge/Dockerfile), locked dependencies and a read-only verification workflow | Build the executable from the reviewed source. The repository no longer distributes old runtime binaries. |
| VM simulation templates and embedded test PKI | [Bicep and gateway templates](../infra) with externally supplied identity and trust | Reuse an approved site network and Arc cluster instead of inferring topology or shipping certificates. |

## Compare results responsibly

The original runtime selected the next 60 database rows. The current one requires a complete UTC minute from one robot. It preserves the four-feature order, scaler, LSTM and mean absolute error calculation. The same recording begins on a minute boundary at 1 Hz, so it is a useful regression fixture. Missing seconds, mixed devices and out-of-order historical inserts intentionally behave differently.

The old trigger acted on each high window. The current example asks for a review on the third consecutive high minute. A change in alarm count does not mean the weights changed. Compare the per-window scores first, then compare the incident policy.

## If you still have a running installation

1. Preserve a read-only export of the old observations, model versions and order IDs. Keep private data outside this repository. There is no in-place conversion of a SQL Edge database or Quorum ledger.
2. Map the legacy asset IDs to stable, unique robot IDs. Decide how to interpret old timestamps and maintain a crosswalk to already-open work orders.
3. Rehearse the migration with a separate journal. Compare the scores on complete windows and account for gaps. Run the new alert query in observation-only mode.
4. Reconcile open interventions before transferring dispatch authority. Do not let both paths open new work orders. Keep the previous evidence for the agreed retention period.
5. Issue new identities and certificates. Removing test files from the current tree does not remove them from Git history. Never reuse the historical test key or any credentials that appeared in the original examples.
