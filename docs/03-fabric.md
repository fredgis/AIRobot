# 03. Microsoft Fabric Real-Time Intelligence

[Gateway](02-edge.md) · [All guides](README.md) · [Next: maintenance](04-maintenance.md)

Imagine receiving the 02:17 message twice after a network outage. The broker has delivered three messages since 02:16, but the drill has only produced two minutes of evidence. That's why the Eventhouse query groups messages by `eventId` before it counts minutes. Activator gets a result only when the third distinct minute qualifies.

## Inspect the routing graph locally

```console
python tools/plan.py
python tools/plan.py
```

Open `.local/plan/eventstream.json`. The source `PlantGateway` is a custom endpoint. Its default stream `AIRobotTelemetry-stream` feeds the `ScoredMinutes` destination. There are no operators that flatten the sample arrays or recompute scores. The [properties](../fabric/eventstream/eventstreamProperties.json) request one day of stream retention and low throughput for a lab. Set production values before activating sources. Eventstream retention is different from Eventhouse retention and from locked evidence storage.

The definition file contains the same two JSON files encoded as `InlineBase64` parts. The builder never calls a REST endpoint. To prepare a site review, edit a local copy of [infra/example.json](../infra/example.json):

| Field | Where it comes from |
| --- | --- |
| `workspaceId` | Workspace hosting the target KQL database. |
| `kqlDatabaseId` | The database item ID. Do not use its parent Eventhouse ID. |
| `kqlDatabaseName` | The KQL database display name. |
| `gatewayImage` | Approved image reference including `@sha256:` and the 64-digit digest. |
| `brokerHost` | Internal MQTT hostname. This is not the Fabric Kafka bootstrap server. |
| `clientId` | Stable MQTT session identifier for one gateway. |

## Connect the modules in a future test environment

Creating an Eventstream can start ingestion immediately. Leave the IoT Operations route disabled until you've checked the destination. Neither the local replay nor CI performs these steps.

1. Use a dedicated workspace on Fabric capacity. Assign a named owner for the data, rules and Power Automate connections. Identify the KQL database by its ID. Stop on ambiguous names.
2. Inspect the database schema for a conflicting `RobotWindows` table. The [schema script](../fabric/eventhouse/schema.kql) uses `.create-merge` for columns and `.create-or-alter` for the mapping and functions. Review `.local/plan/schema.kql` as one database script. Do not split multiline functions at newlines. An existing incompatible column type requires a separate migration.
3. Use one Eventstream named `AIRobotTelemetry`. For an existing item, compare its saved definition with the generated parts. Preserve unrelated nodes and platform-managed settings. Skip identical definitions. For an absent item, create it once and record the item ID. Inspect the running topology and destination state after any approved change.
4. The destination uses `ProcessedIngestion` and JSON input. Verify column names and types in a sample before switching on traffic. The `RobotWindowJson` mapping is available for explicit JSON ingestion and replay tools. The processed destination does not reference that named mapping automatically.
5. In the source details, select the Kafka protocol and Entra ID authentication. Record the bootstrap host **including the port** and the exact generated topic. Use the Azure IoT Operations extension identity. The current integration requires Contributor or higher in the receiving workspace. Isolate this workspace from unrelated production data.
6. Review the [forwarding template](../infra/azure/forwarding.bicep). Supply the existing IoT Operations instance, custom location resource ID, data flow profile, local MQTT endpoint, Kafka bootstrap address and topic. The template names the new endpoint `airobot-eventstream` and the flow `airobot-windows`. It requests disk persistence. `enableFlow` defaults to `false`.
7. Test with a single authorized robot and a **non-dispatching** action. Compare the broker's pending queue, the Eventstream data preview and the Eventhouse row count. Confirm that a duplicate delivery does not produce another incident.

The path uses a Kafka-compatible endpoint directly. No separate Event Hubs namespace is necessary. No broker password, Kafka connection string or workspace credential belongs in Git.

## Query the evidence

`RobotWindows` is the raw arrival log. Two deliveries can contain the same event. The stored functions operate on half-open UTC ranges: include the start, exclude the end.

| Function | Behavior |
| --- | --- |
| `ScoredWindows(fromUtc, untilUtc)` | Groups arrivals by `eventId`. Keeps one copy only when the payloads agree. Checks the contract version, minute alignment, sample count, robot key and finite scores. |
| `MaintenanceIncidents(fromUtc, untilUtc)` | Reads two minutes before the requested range, checks that streaks 1, 2 and 3 agree on onset, robot, threshold and model version, then returns the third minute. |

The gateway rejects malformed rows before publishing. The KQL projection is not a substitute for validating each four-value row. An audit writer must retrieve and validate the exact three windows again.

### Historical replay

If you've loaded the recording into an isolated test database, compare this result with `.local/incidents.jsonl`:

```kusto
MaintenanceIncidents(datetime(2010-01-01), datetime(2010-01-02))
| where robotId == 'drill-01'
```

To see the minutes leading up to the alert:

```kusto
ScoredWindows(datetime(2010-01-01 02:11:00), datetime(2010-01-01 02:19:00))
| where robotId == 'drill-01'
| project windowStart, score, threshold, streak, episodeId
| order by windowStart asc
```

The two isolated crossings reset. The third high minute in the sustained run has `eventId = drill-01-201001010218` and `episodeId = drill-01-201001010216`. A repeated delivery at 02:17 cannot count as a third distinct minute.

## Configure the alert owner and rule

Use [activator.kql](../fabric/eventhouse/activator.kql) in a KQL queryset. For a lab, schedule a one-minute evaluation over its ten-minute lookback. Configure **Set alert** on each result. In Activator, add a custom Power Automate action and map all seven [incident fields](../contracts/incident.schema.json) by name. Keep the flow pointed at a test environment until the receiving side enforces uniqueness.

With a ten-minute lookback, a query at 02:20 can return the same incident as the query at 02:19. Let both runs try to create the same case. Only the one that succeeds should ask for approval. A cooldown won't protect you from a retry after it expires. If a window arrives more than ten minutes late, [reconcile the missed interval](OPERATIONS.md#reconcile-late-data) before dispatching anyone.

## Build a dashboard and a feedback loop

Use [fleet.kql](../fabric/eventhouse/fleet.kql) for a robot status table and [temperature.kql](../fabric/eventhouse/temperature.kql) for a four-hour trend. The example marks a robot stale after five minutes; a robot silent longer than the one-hour query range drops out entirely. Join against an asset inventory if absence must raise a separate alarm.

Enable OneLake availability on `RobotWindows` and make it visible as a lakehouse table. Connect the Dataverse work order table using **Link to Fabric**. The notebook expects the `RobotWindows` and `msdyn_workorder` shortcuts by default. Eventhouse retention also affects data exposed through OneLake. Keep the required evidence separately.

If you add an operations agent, restrict it to explaining deviations in Teams. Do not give it a work order tool, an approval identity or access to machine controls.

## References

[IoT Operations to Fabric](https://learn.microsoft.com/azure/iot-operations/connect-to-cloud/howto-configure-fabric-real-time-intelligence) · [Eventstream definition](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/eventstream-definition) · [KQL alert semantics](https://learn.microsoft.com/fabric/real-time-intelligence/data-activator/ingestion/ingestion-kql-querysets) · [OneLake availability](https://learn.microsoft.com/fabric/real-time-intelligence/event-house-onelake-availability) · [Dataverse shortcuts](https://learn.microsoft.com/power-apps/maker/data-platform/azure-synapse-link-view-in-fabric).
