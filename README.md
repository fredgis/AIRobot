![AIRobot 2027: predictive maintenance with Microsoft Fabric](docs/images/banner.png)

# AIRobot 2027

AIRobot detects unusual changes in the way an industrial drill runs. It compares the drill's speed and bit friction with the temperatures of the bit and the coolant. If the readings look abnormal for three minutes in a row, AIRobot flags the drill for inspection.

The [recording and ONNX models from the 2020 project](docs/MIGRATION.md) cover 9 hours and 36 minutes of simulated drilling. You can replay the shift in the cockpit or [from a terminal](#replay-the-shift).

## Control cockpit

On Windows, install Python 3.12 and double-click [`AIRobot.cmd`](AIRobot.cmd) in the project folder. The cockpit opens in your browser at `http://127.0.0.1:8727`. On first use, select **Local** and **Run setup**. Once the five steps are complete, you'll see **Recalculate scores** in its place.

[![Local cockpit showing drill-01 at 02:18 UTC, with a score of 1.136 after three minutes above the 0.9 threshold.](docs/images/cockpit-local.png)](docs/images/cockpit-local.png)

Select **Inspect incident** to jump to 02:18. Switch from **ONNX score** to **Bit friction** or **Drill temperature** to see what changed over the same minutes. **Sample order** opens the proposed work order as a local JSON file.

| Control | What it does in Local mode |
| --- | --- |
| **Start** | Plays 1, 5 or 20 recorded minutes per second. |
| **Stop** | Pauses at the current minute. Press Start to resume. |
| **Reset** | Rewinds to midnight. The scores and sample order stay on disk. |

**Online** is a preview. **Generate local preview** writes the gateway and Fabric configuration files on your PC using example settings. The controls marked **To build** are disabled. Neither mode connects to a robot or deploys cloud resources.

[View the Online screen](docs/images/cockpit-online.png) · [Setup and troubleshooting](docs/INSTALLATION.md#local-console)

## Architecture

The gateway runs the model on site. If the factory loses its internet connection, scoring continues and the queued results go to Microsoft Fabric when the link returns. The diagram shows the proposed setup for a fleet of robots. Dynamics 365 Field Service handles maintenance jobs. Only the plant controller operates the drill.

[![AIRobot target architecture: the drilling robot feeds a local ONNX gateway, Microsoft Fabric detects persistent drift, and maintenance reports feed the next model.](docs/images/architecture.png)](docs/images/architecture.png)

[Overview](docs/images/overview.png) · [Editable draw.io file](docs/diagrams/AIRobot-2027.drawio) · [Architecture guide](docs/ARCHITECTURE.md)

## How AIRobot detects an anomaly

The gateway collects four readings per second. At the end of each minute it puts all 240 values on a common scale. An LSTM autoencoder trained on normal drilling cycles then tries to reproduce that minute of data.

The score is the average size of the errors between the scaled readings and the model's estimates. It measures how far the drill's behavior differs from what the model learned. **A score of `0.953` does not mean a 95.3% chance of failure.** The score alone can't tell you which part to replace.

```mermaid
flowchart TB
    subgraph site["1 · Factory gateway"]
      direction LR
      input["4 signals<br/>60 seconds"] --> model["ONNX Runtime<br/>Reconstruction error"]
      model --> run["Count consecutive scores ≥ 0.9<br/>Reset on a low score or gap"]
      run --> db[("SQLite<br/>Queue each minute")]
    end
    subgraph cloud["2 · Microsoft Fabric"]
      direction LR
      ingest["Eventstream"] --> kql["Eventhouse<br/>Deduplicate by eventId"]
      kql --> check["KQL checks the same episode<br/>02:16, 02:17 and 02:18"]
      check ==>|All three high| alert["Activator<br/>Incident at 02:16"]
    end
    subgraph service["3 · Maintenance"]
      direction LR
      claim["Power Automate<br/>Claim incident ID once"] ==> vote{"Required approvals?"}
      vote ==>|Refused| stop["Archive refusal"]
      vote ==>|Approved| order["Archive evidence<br/>One Field Service order"]
      order -.->|Technician report| feedback["Dataverse to OneLake<br/>Evaluate the model"]
    end
    site -->|MQTT via IoT Operations to Kafka| cloud
    cloud ==>|Review request| service
    classDef edge fill:#E6F2FF,stroke:#096BAF,color:#103854
    classDef fabric fill:#DAF4EB,stroke:#057569,color:#064B43
    classDef action fill:#F1EBFF,stroke:#7151A4,color:#45296F
    classDef refusal fill:#FFF0E2,stroke:#A64C15,color:#662A0F
    class input,model,run,db edge
    class ingest,kql,check,alert,feedback fabric
    class claim,vote,order action
    class stop refusal
    style site fill:transparent,stroke:#096BAF,stroke-width:2px
    style cloud fill:transparent,stroke:#057569,stroke-width:2px
    style service fill:transparent,stroke:#7151A4,stroke-width:2px
    linkStyle 0,1,2,10 stroke:#167DC2
    linkStyle 3,4,9 stroke:#139983
    linkStyle 5,6,8,11 stroke:#9368C9
    linkStyle 7 stroke:#D87324
```

**Legend:** 🟦 Factory and gateway · 🟩 Fabric analytics and feedback · 🟪 Approval and dispatch · 🟧 Refusal, no work order

| Arrow | What travels along it |
| --- | --- |
| `──▶` Solid | Sensor readings, scores and the running count, including normal minutes. |
| `━━▶` Thick | A request or decision. Critical assets need both the plant and the manufacturer to approve. |
| `┄┄▶` Dashed | The technician's diagnosis, used to evaluate the model. It never controls the drill. |

## The 02:16 incident on `drill-01`

The first two spikes lasted a minute each. At 02:11 UTC the score went above `0.9` and at 02:12 it dropped back below. The same thing happened at 02:13 and 02:14. Each time, the gateway reset its count.

At 02:16 the score rose to `0.953` and kept climbing. It reached `1.029` the next minute and `1.136` the minute after that. The gateway had its third complete minute of evidence at 02:18:59.

```text
FACTORY
  drill-01: speed, bit friction, drill and coolant temperatures
      |  4 readings per second for 60 seconds
      v
  ONNX Runtime reconstructs the 240 standardized values
      |  score = mean absolute reconstruction error
      v
  Gateway counts consecutive minutes at or above 0.9
      |  SQLite keeps unsent windows during an outage
      v
  MQTT -> Azure IoT Operations -> Fabric Eventstream
                                      |
MICROSOFT FABRIC                      v
  Eventhouse / KQL counts each minute once
      |
      +-- 02:11 and 02:13: isolated spikes, counter resets
      |
      +-- 02:16       02:17       02:18
          0.953  ---> 1.029  ---> 1.136
          onset                   third high minute
                                      |
                                      v
  Activator -> Power Automate: one case for the 02:16 episode
      |
      +-- Refused  -> archive the decision, no work order
      +-- Pending  -> keep the case open
      +-- Approved -> archive evidence -> Field Service work order
                                               |
                                               v
  Model evaluation <- OneLake <- Dataverse <- Technician's report
```

The score stayed high for another 64 minutes. That accounts for all 69 minutes above the threshold: two isolated spikes and a single 67-minute run. Only that run qualified for review.

The incident ID, `drill-01-201001010216`, records when the run began. The alert refers to 02:18, the minute that confirmed it. If Activator sends the alert twice, Power Automate uses the ID to find the existing case.

The [sample asset register](samples/assets.json) lists `drill-01` as critical, so the plant supervisor and the manufacturer both have to approve the work. After the inspection, the technician records the fault or marks the alert as a false alarm.

## Replay the shift

The terminal example writes to `.local/`, separate from the cockpit's `.local/console/` directory. Run these commands from the repository root with the .NET 10 SDK and Python 3.12:

```console
dotnet restore AIRobot.slnx --locked-mode
dotnet run -c Release --project src/AIRobot --no-restore -- replay
python -m maintenance.review samples/approve.json
```

Open `.local/incidents.jsonl` first. Its single entry points to the 02:18 window in `.local/windows.jsonl`, which holds all 576 scores. The file under `.local/reviews/` includes the readings for 02:16 through 02:18, both approvals and the proposed Field Service request.

> [!TIP]
> Run the last two commands again. `0 new` means the gateway recognized the recording. `unchanged` means the same decision was already on file.

## Module guides

| Module | What to look for |
| --- | --- |
| [01 · Factory](docs/01-factory.md) | The same second of drilling as a CSV row and an OPC UA message. |
| [02 · Gateway](docs/02-edge.md) | What SQLite saves if the gateway restarts halfway through a minute. |
| [03 · Microsoft Fabric](docs/03-fabric.md) | The KQL that stops a duplicate delivery counting as another minute. |
| [04 · Maintenance](docs/04-maintenance.md) | The difference between a refusal and a missing signature. |
| [05 · Model delivery](docs/05-model-delivery.md) | How to compare a candidate model with the original on the same recording. |

For a live plant, start with the [site prerequisites](docs/INSTALLATION.md#site-prerequisites). The replay uses local files in place of Fabric and the approval flow.

[Installation](docs/INSTALLATION.md) · [Operations](docs/OPERATIONS.md) · [What changed since 2020](docs/MIGRATION.md) · [All guides](docs/README.md)

[Contribute](docs/CONTRIBUTING.md) · [Report a bug](https://github.com/fredgis/AIRobot/issues/new) · [Security](docs/SECURITY.md) · [MIT license](LICENSE)
