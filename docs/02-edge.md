# 02. Gateway and offline inference

[Factory](01-factory.md) · [All guides](README.md) · [Next: Fabric](03-fabric.md)

Suppose the gateway restarts at 02:18:37. The first 37 readings are already in SQLite. When the broker delivers the rest, the gateway can finish that minute without asking the drill to repeat anything.

You can follow both `replay` and `edge` through the same [window store](../src/AIRobot/Edge/WindowStore.cs) and [ONNX code](../src/AIRobot/Edge/OnnxModel.cs). Only `edge` connects to MQTT. Neither needs SQL Server, a timer job or Blob Storage.

## What happens to a reading

1. Use the UTC minute and robot ID as the lookup key. Place each observation in the slot matching its second. Identical retransmissions occupy the same slot.
2. Persist partial windows in SQLite. If a reading disagrees with an existing slot, reject it. Never overwrite the observation used for a past decision.
3. Run inference only once all 60 slots are present. The model sees the four columns in [the documented order](01-factory.md#examine-the-recording).
4. Commit the result and its pending delivery flag in one transaction. A sealed minute becomes the robot's high-water mark. Sealing a later minute discards older incomplete buffers. A gap breaks the anomaly streak.
5. Publish the full [window](../contracts/window.schema.json) at QoS 1. Set `delivered` only after a successful publish acknowledgment. A process crash between those operations can produce a duplicate. The same event ID makes that duplicate detectable.

```mermaid
flowchart LR
    sample["Reading"] --> slot{"Slot occupied?"}
    slot -->|Same values| ignore["Keep original"]
    slot -->|Different values| conflict["Reject conflict"]
    slot -->|No| buffer[("SQLite buffer")]
    buffer -->|60 slots| score["Score with ONNX"]
    score --> journal[("Window and outbox")]
    journal --> send["Publish QoS 1"]
    send -->|PUBACK| sent["Mark delivered"]
    send -.->|Restart before confirmation| journal
    classDef input fill:#E6F2FF,stroke:#096BAF,color:#103854
    classDef durable fill:#DAF4EB,stroke:#057569,color:#064B43
    classDef reject fill:#FFF0E2,stroke:#A64C15,color:#662A0F
    class sample,slot,score,send input
    class buffer,journal,ignore,sent durable
    class conflict reject
```

Blue boxes show processing, green boxes show what the gateway keeps, and orange marks a conflict. Solid arrows follow a reading through delivery. The dashed arrow shows what the gateway retries after a restart.

## Reproduce a score

The [manifest](../models/manifest.json) defines the feature order, window size, version, threshold and SHA-256 digest of each ONNX file. The process checks the manifest before opening either model and reuses both inference sessions.

| Step | Input | Output |
| --- | --- | --- |
| `pipeline_std.onnx` | `float64[60,4]`, raw measurements | `float32[60,4]`, standardized values |
| `model_final.onnx` | `float32[1,60,4]`, one ordered sequence | `float32[1,60,4]`, reconstructed sequence |
| Mean absolute error | 240 absolute differences in standardized units | One score, with `score >= 0.9` considered high by the bundled model |

For the first simulated minute, the score is approximately `0.48219`. The first two isolated high scores never qualify. The 02:16, 02:17 and 02:18 windows score approximately `0.95335`, `1.02910` and `1.13590`. Floating point output can vary by runtime. [Module 5](05-model-delivery.md) checks that these differences do not change the threshold decisions.

The `0.9` threshold belongs to this model and this recording. Changing it halfway through a run starts a new count, just as changing the model would. To compare two thresholds on the same shift, give each replay its own directory.

## MQTT settings for a future site

The [gateway adapter](../src/AIRobot/Edge/MqttGateway.cs) uses MQTT 5 over TLS on port 8883. It expects an **X.509 listener**. An IoT Operations listener configured only for Kubernetes service account tokens is not interchangeable with it.

| Variable | Value supplied by the operator |
| --- | --- |
| `AIROBOT_MQTT_HOST` | Broker DNS name matching its server certificate. No scheme or port. |
| `AIROBOT_MQTT_CLIENT_ID` | Stable, unique ID for the gateway. Reuse it on restart with the same volume. |
| `AIROBOT_TLS_DIR` | Read-only directory with `tls.crt`, `tls.key` and `ca.crt`. The CA bundle validates the broker. |
| `AIROBOT_STATE_DIR` | Writable persistent directory for `gateway.db` and SQLite's WAL and shared-memory files. |
| `AIROBOT_MODELS` | Optional directory containing the validated manifest and both model files. Defaults to the published `models` directory. |

The gateway subscribes to `airobot/v1/+/readings` and publishes to `airobot/v1/<robotId>/windows`. It requests a persistent session with a 24-hour expiry. Grant access only to those directions and topics. It never subscribes to its own output or exposes a control path.

The broker receives the input acknowledgment after the state transaction. The adapter logs and acknowledges malformed payloads and topic mismatches to avoid a poison-message loop. Conflicting slots, late unknown readings, disk faults and inference failures stop the process without deliberately acknowledging the failed observation. Investigate repeated restarts before resuming. The [operations guide](OPERATIONS.md) explains how to recover without discarding the outbox.

## Storage and disconnection

| Layer | Survives | Operator responsibility |
| --- | --- | --- |
| SQLite on the gateway | A process restart with the same volume. | Provide local block storage with file locking and enough free space. One writer owns the journal. |
| Broker session | Short disconnects within the negotiated expiry. | Configure broker persistence, subscriber queue storage, expiry and limits. A disk buffer alone does not guarantee restart survival. |
| Cloud data flow | A temporary Fabric outage while the broker retains unacknowledged messages. | Enable dynamic persistence on the broker and request disk persistence on the data flow. Test the outage duration before relying on it. |

The live database prunes acknowledged windows older than seven days relative to the latest window for each robot. It never trims pending deliveries. The replay database does not send or prune its records. Allow for SQLite overhead, the write-ahead log and the longest outage. Use `robots × 1,440 windows/day × measured payload bytes × days` as a lower bound. The 10 GiB claim in the example is a starting point, not a sizing recommendation.

## Package without connecting

The [Dockerfile](../infra/edge/Dockerfile) restores locked dependencies and builds from source. It copies the versioned model pair into the runtime image. To test the container locally with Docker on a Linux host, override its default `edge` command:

```bash
docker build -f infra/edge/Dockerfile -t airobot:local .
docker run --rm --network none -v "$PWD/data:/app/data:ro" --tmpfs /app/.local:mode=1777 airobot:local replay
```

The [Kubernetes template](../infra/edge/gateway.yaml) uses a single replica, `Recreate`, an external `airobot-client-tls` Secret, a persistent volume and a read-only root filesystem. Supply a storage class, trusted certificate chain and registry access before using it. [Render the manifest locally](INSTALLATION.md#prepare-files-without-deploying) to inspect the exact digest and names. The template does not install Azure IoT Operations or enroll a cluster in Arc.

References: [X.509 listener and topic authorization](https://learn.microsoft.com/azure/iot-operations/manage-mqtt-broker/tutorial-tls-x509) · [Disk persistence](https://learn.microsoft.com/azure/iot-operations/connect-to-cloud/howto-configure-disk-persistence).
