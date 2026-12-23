![AIRobot 2027: predictive maintenance with Microsoft Fabric](docs/images/banner.png)

# AIRobot 2027

Back in 2020 we built a demo around a simple question: could a drilling robot ask for maintenance before it broke down? We kept the [original recording and trained models](docs/MIGRATION.md) so you can see what the drill was doing when it raised the alarm.

The tricky part is deciding when to call someone. In just under ten hours of simulated drilling, the model flagged 69 minutes. Two were isolated spikes. The other 67 were consecutive. We'd want a technician to investigate that stretch once.

> [!NOTE]
> You can replay the whole shift on a laptop. The gateway runs the real ONNX models. The approval example writes files locally, so you won't need a cloud account or send anyone a work order.

## Architecture

The gateway scores each minute at the factory, even when the internet connection drops. In the proposed deployment, Microsoft Fabric monitors the fleet and Dynamics 365 Field Service handles approved jobs. The plant controller stays in charge of the machine.

[![AIRobot target architecture: the drilling robot feeds a local ONNX gateway, Microsoft Fabric detects persistent drift, and maintenance reports feed the next model.](docs/images/architecture.png)](docs/images/architecture.png)

[Overview](docs/images/overview.png) · [Editable draw.io file](docs/diagrams/AIRobot-2027.drawio) · [Architecture guide](docs/ARCHITECTURE.md)

## How the gateway and Fabric share the work

Every second, `drill-01` reports speed, bit friction and two temperatures. The gateway scales those readings and asks an LSTM autoencoder to reconstruct the last complete minute. The score is the average absolute difference across all 240 values. A high score means the pattern looks unfamiliar. It doesn't identify the faulty part.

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

## Inside drill-01: why the alert says 02:18 but the incident ID says 02:16

At 02:11 UTC, the score crosses `0.9`. By 02:12 it's back below the threshold. The same thing happens at 02:13. If we'd called a technician on the first high score, we'd have sent two requests before the sustained drift even started.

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

The first high minute in that run gives the incident its name: `drill-01-201001010216`. The third minute isn't complete until the last sample arrives at 02:18:59 UTC. The next 64 high minutes belong to the same incident. If Activator sees it again, the flow looks up the existing case by ID.

**The score measures how far the readings stray from normal operation. It isn't the probability of a breakdown.** A score of `0.953` doesn't mean there's a 95.3% chance the drill will fail.

For this critical drill, both the plant and the manufacturer must approve the job. The technician then records what they found, including false alarms. In the local replay, you can inspect the proposed requests in JSON files without sending a work order.

## Replay the shift

From the repository root, with the .NET 10 SDK and Python 3.12:

```console
dotnet restore AIRobot.slnx --locked-mode
dotnet run -c Release --project src/AIRobot --no-restore -- replay
python -m maintenance.review samples/approve.json
```

Look in `.local/windows.jsonl` for the 576 scored minutes, then open `.local/incidents.jsonl`. It has just one line. The file in `.local/reviews/` contains the three minutes that triggered the review, both sample votes and the request that would go to Field Service.

> [!TIP]
> Run the last two commands again. `0 new` means the gateway recognized the recording. `unchanged` means the same decision was already on file.

## Where to look in the code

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
