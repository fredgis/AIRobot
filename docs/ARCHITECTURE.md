# Architecture

A drill can run hotter because it is cutting faster, because coolant is warmer or because something is wrong. AIRobot learns how four signals normally vary together. The gateway reports how far a minute of readings departs from that pattern. A maintenance planner decides whether to send someone.

![Overview: a drilling robot and an offline-capable gateway feed Fabric and Field Service. The technician's report returns to OneLake for model evaluation.](images/overview.png)

[Detailed drawing](images/architecture.png) · [Two editable draw.io pages](diagrams/AIRobot-2027.drawio) · [Installation](INSTALLATION.md)

## Read the detailed drawing

Start at **01 Factory**, in the lower left. Follow the blue arrows through the gateway to Microsoft Fabric, then to Maintenance. Follow the green arrows back from the technician to OneLake. The dashed purple arrows show how the site receives an approved model. They describe software distribution, not a command channel to the robot.

| Module | Responsibility | What runs without a tenant |
| --- | --- | --- |
| 01 Factory | The controller owns the machine. A read-only OPC UA connection exposes four tags. | Replay a timestamped CSV or emit normalized JSON readings. |
| 02 Gateway | Azure IoT Operations supplies the local MQTT broker. A separate .NET process runs the ONNX pair and journals results on the site volume. | Run the same scoring and persistence code against the recording. The MQTT adapter needs an existing broker. |
| 03 Fabric | Eventstream routes scored minutes to Eventhouse. A KQL query supplies incident IDs to Activator. | Render the definition, bind the KQL against the table schema and inspect the equivalent incident projection from the replay. |
| 04 Maintenance | Power Automate collects approvals. Dataverse enforces a unique work order key. Azure Blob Storage preserves the evidence. | Evaluate sample votes and build create-only Blob and Field Service requests. The local tool never sends them. |
| 05 Model delivery | Data Science evaluates the feedback. An approved model and scaler travel in a versioned gateway image. | Run the notebook with sample feedback, train a candidate, compare ONNX scores and inspect the GitOps manifest. |

The diagram is a **target architecture**. The repository does not include tenant connections, a preconfigured Dynamics environment, a live Activator rule or a running deployment. The [site checklist](INSTALLATION.md#site-prerequisites) identifies what an operator must supply. No Fabric or Azure subscription is needed for the local path.

## Why score at the factory?

The controller and its safety functions remain independent of the analytics system. Each new UTC minute gives the model 60 ordered observations of temperature, friction, speed and coolant temperature. The gateway computes the mean absolute reconstruction error. A high error means the model struggled to reconstruct the observations. It cannot tell you when the drill will fail or which part to replace.

The gateway commits the score, the observations and the delivery state together. The MQTT broker can keep accepting messages when its link to Fabric goes down. These are separate failure cases: the local journal protects messages not yet acknowledged by the broker, while the broker's own persistent subscriber queue protects the route to Fabric. Both require storage and a tested outage budget.

The gateway sends a single [window envelope](../contracts/window.schema.json) instead of a flag file pointing at another upload. The score and its evidence therefore travel together. This costs more bandwidth than sending only anomalies, but a reviewer can inspect nominal minutes, missed faults and threshold changes as well. On a constrained site, measure the actual message rate before committing to that policy.

## The clock and the keys

AIRobot uses event time. Arrival time can change on a retry. The default robot ID must be unique across the fleet. Choose a stable, site-qualified name before connecting two factories.

| Identity | Example | Meaning |
| --- | --- | --- |
| Sample | `drill-01`, `2010-01-01T02:16:37Z` | Slot 37 in the 02:16 UTC window. A different reading in the same slot is a conflict. |
| `eventId` | `drill-01-201001010218` | One sealed minute. The model version belongs to its evidence, not its key. |
| `episodeId` | `drill-01-201001010216` | The first minute of the current run at or above the threshold. Normal readings have no episode ID. |
| `incidentId` | `drill-01-201001010216` | The episode ID after the third consecutive high window. It remains stable through retries, approval, service and feedback. |

A gap, a normal minute or a change of model version or threshold ends the current run. In the recording, isolated spikes at 02:11 and 02:13 never reach the third minute. The sustained deviation starts at 02:16. The 02:18 window closes when its last observation arrives at 02:18:59. Later high scores describe the same episode.

## What a retry does

| Replay point | Guarantee | Limit |
| --- | --- | --- |
| Reading or CSV import | Identical slots do not change a sealed window. A conflicting value fails the operation. | Only the current data history can prove equality. An older unknown minute behind the high-water mark is rejected. |
| Gateway crash after MQTT publish | A pending window can be sent again with the same `eventId`. | MQTT QoS 1 is at least once. A broker acknowledgment is not a Fabric acknowledgment. |
| Eventhouse | `ScoredWindows` collapses matching copies and withholds conflicting copies from the requested time range. | The raw table remains append-only. Consumers must use the deduplicated projection or implement its equivalent. |
| Overlapping Activator queries | The same trigger carries the same `incidentId`. | The receiving flow must claim it before asking for approval. A query alone cannot enforce uniqueness across runs. |
| Work order and evidence | Conditional creation prevents overwriting an existing record. | Blob and Dataverse do not share a transaction. Reconcile a partial completion using the same key. |
| Training | A repeated candidate version with the same recipe and training data reuses its files. | Use a new version for a changed recipe. Serialize promotion and MLflow logging per version. |

## Who can authorize an intervention?

The design assumes that the plant and manufacturer accept a shared approval system. A critical asset requires both parties. A retention-locked blob records their responses and the three triggering windows. This replaces the original consortium **only under that trust assumption**. Storage retention cannot provide consensus among mutually distrustful organizations. If independent validation is contractual, review that requirement before adopting Module 4.

Operations agent suggestions in Teams, dashboards and inventory integration are optional. Removing them must not change which alerts qualify for a work order. The agent has no authority to approve a request, send machine commands or order parts.

## Implementation references

The design follows Microsoft's [predictive maintenance reference architecture](https://learn.microsoft.com/fabric/real-time-intelligence/architectures/predictive-maintenance) for the analytics layer. The [IoT Operations to Fabric connection](https://learn.microsoft.com/azure/iot-operations/connect-to-cloud/howto-configure-fabric-real-time-intelligence) supports a direct Kafka endpoint. AIRobot keeps inference on site so that a cloud outage does not stop scoring.

[Next: run the recording](INSTALLATION.md) · [All guides](README.md)
