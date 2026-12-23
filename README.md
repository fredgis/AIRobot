![AIRobot 2027: predictive maintenance with Microsoft Fabric](docs/images/banner.png)

# AIRobot 2027

At 02:11, a drilling robot crosses its anomaly threshold. A minute later, the score is back to normal. At 02:16, it climbs again and stays high. When should the plant call a technician?

AIRobot is an open-source predictive maintenance lab. It runs the original drilling robot simulation through an ONNX model on the factory gateway. Microsoft Fabric is the target for fleet monitoring. An approved incident can become a Dynamics 365 Field Service work order.

> [!NOTE]
> **Try it on your laptop.** The recording, both ONNX models and example approvals are in the repository. The local run needs no cloud account, sends no requests to business systems and never controls a machine.

## Architecture

[![AIRobot target architecture: the drilling robot feeds a local ONNX gateway, Microsoft Fabric detects persistent drift, and maintenance reports feed the next model.](docs/images/architecture.png)](docs/images/architecture.png)

[Overview](docs/images/overview.png) · [Editable draw.io file](docs/diagrams/AIRobot-2027.drawio) · [Architecture guide](docs/ARCHITECTURE.md)

## Replay the shift

From the repository root, with the .NET 10 SDK and Python 3.12:

```console
dotnet restore AIRobot.slnx --locked-mode
dotnet run -c Release --project src/AIRobot --no-restore -- replay
python -m maintenance.review samples/approve.json
```

The 34,560 simulated readings produce 576 scored minutes. **69 minutes cross the threshold, but only one incident qualifies.** Open `.local/incidents.jsonl` to see why the trigger time differs from the incident ID.

> [!TIP]
> Run the last two commands again. Look for `0 new` and `unchanged`. The second pass keeps the original decision and prepares no additional work order.

## Five modules, one incident

| Module | Follow `drill-01` through the drawing |
| --- | --- |
| [01 · Factory](docs/01-factory.md) | Inspect the four signals and the OPC UA message that represents one second. |
| [02 · Gateway](docs/02-edge.md) | Reconstruct each minute with ONNX Runtime. Keep scoring through an outage. |
| [03 · Microsoft Fabric](docs/03-fabric.md) | Route windows through Eventstream and use KQL to find the third consecutive high score. |
| [04 · Maintenance](docs/04-maintenance.md) | Compare approval and rejection. Inspect the evidence and the proposed Field Service request. |
| [05 · Model delivery](docs/05-model-delivery.md) | Use technician feedback to evaluate the next model before it reaches a gateway. |

> [!IMPORTANT]
> **The cloud diagram shows the target.** This revision ships code, templates and a local rehearsal. The [site checklist](docs/INSTALLATION.md#site-prerequisites) covers the connections, permissions and approvals required before deployment.

[Installation](docs/INSTALLATION.md) · [Operations](docs/OPERATIONS.md) · [What changed since 2020](docs/MIGRATION.md) · [All guides](docs/README.md)

[Contribute](docs/CONTRIBUTING.md) · [Report a bug](https://github.com/fredgis/AIRobot/issues/new) · [Security](docs/SECURITY.md) · [MIT license](LICENSE)
