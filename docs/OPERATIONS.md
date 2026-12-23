# Operations and recovery

[All guides](README.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md)

If you have an incident ID, start with the recording below. If a site has just come back online, go straight to [reconciling late data](#reconcile-late-data) before you restart dispatch.

## Trace the sample incident

Start with `incidentId = drill-01-201001010216`. Its suffix is the first high minute. The triggering window ends at `02:18:59Z`.

| Where | Look for |
| --- | --- |
| `.local/incidents.jsonl` | A single row with that ID and trigger `drill-01-201001010218`. |
| `.local/windows.jsonl` | Windows 02:16, 02:17 and 02:18. Each has the same `episodeId` and version, with streaks 1, 2 and 3. |
| `.local/reviews` | A single JSON file named after the incident. Check the evidence array, responses and `If-None-Match` headers. |
| `.local/rejected` | The refusal rehearsal contains an archive request and no work order. |
| [Review notebook](../fabric/notebooks/ReviewAndTrain.ipynb) | One example confirmed fault after joining the fictional technician report. |

To repeat from a fresh start, use `AIROBOT_DEMO_DIR` and a different review `--out` directory. Do not erase a live gateway database to reset a demo. A standalone copy of an open SQLite database can omit committed changes held in its WAL. Take a consistent backup using SQLite backup tooling or stop the writer before taking a volume snapshot.

## Before enabling a site

1. Name the owner of each route, the on-call engineer, the approval owner and the person who can suspend dispatch. Record all resource IDs outside the public repository. Check the [installation prerequisites](INSTALLATION.md#site-prerequisites).
2. Provision and test private connectivity, DNS and role assignments separately. Confirm that only the intended writer can create evidence. Review the proposed retention period with the records owner. Test in a disposable container before locking any policy.
3. Prepare the database schema and eventstream in an isolated workspace. Leave the maintenance action and forwarding flow disabled. Verify the image digest, persistent volume and broker identity before starting the gateway.
4. Test one robot. Temporarily interrupt the **test data path**, not the industrial controller. Verify that the broker queues messages, the gateway keeps scoring and the outbox drains after reconnection. Count distinct IDs as well as raw deliveries.
5. Replay duplicate alerts in a non-dispatching environment. Verify one claim, one approval reference and at most one work order. Check a refusal and an incomplete signature separately. Reconcile a simulated interruption between evidence and order creation.
6. Obtain explicit operational sign-off for the release, active forwarding, WORM lock and any work order or inventory side effects. Enable dispatch last. Keep a rollback plan with the previous digest and configuration.

## Troubleshooting

| Symptom | First check | Recovery |
| --- | --- | --- |
| `A compatible .NET SDK ... was not found` | Compare `dotnet --list-sdks` with [global.json](../global.json). | Install an SDK in the 10.0 family. A runtime alone cannot build the project. |
| Restore or native library failure | Verify OS, architecture, package source, lock files and available disk. | Restore in locked mode. For Linux, use the repository image with its native dependencies. |
| `does not match the model manifest` | Check `AIROBOT_MODELS` and compare both model digests with the manifest. | Restore the full approved model directory. Do not edit a checksum to silence the error. |
| `0 new` when comparing models | The database already contains those event IDs. | Keep that history and use a new experiment directory. |
| No complete minutes | Check source time, quality status, tag casing and the frequency of unchanged tags. | Fix the source mapping. Do not fill missing seconds with zeros. |
| Gateway restarts repeatedly | Check certificate validity, server DNS, QoS grant, duplicate client IDs, SQLite locks and free space. | Fix the cause before restarting with the original volume. A conflicting input must be investigated, not blindly retried. |
| Broker receives windows but Fabric is empty | Check the data flow mode, persistence, Kafka topic, Entra identity and destination database ID. | Verify the receiving workspace and table mapping. Preserve queues and the original event IDs. |
| Duplicate raw rows | Compare raw count, distinct IDs and `ScoredWindows` for the same interval. | Identical retries are expected. Quarantine inconsistent payloads and inspect the publisher. |
| An alert repeats | Check the case alternate key, its active index and the existing approval reference. | Resume from the stored state. Do not send a new approval request from each trigger. |
| Review says `A different decision already exists` | Compare the original file, approval times, policy and lookup IDs. | Keep the first decision. Use a different output directory only for a separate experiment. |
| A work order has no feedback | Check `air_incidentid`, `air_diagnosis`, Dataverse link health and the selected UTC interval. | Treat it as unreviewed until a technician provides a finding. |

## Reconcile late data

If the site reconnects at 03:00, the live query only looks back to 02:50. It won't find an incident that qualified at 02:18, even if the broker just delivered the readings. Save the end of the last UTC interval you checked successfully. Start there and compare the results with the cases in Dataverse. For the sample shift, the query looks like this:

```kusto
MaintenanceIncidents(datetime(2010-01-01 02:00:00), datetime(2010-01-01 03:00:00))
| project incidentId, robotId, windowStart, eventId, modelVersion
```

Use the actual affected interval for a site. Check every missing incident against current asset state and the intervention log. A repair may already have happened during the outage. Route stale candidates to a person rather than directly to dispatch. Preserve the original incident ID on any approved recovery. For a claimed incident with an archive but no work order, verify the evidence and retry the conditional work order create only.

## Roll back safely

Suspend the external action first if a release causes unexpected dispatches. Keep ingestion running when possible. Point the pilot manifest at the previous image digest and restore the matching threshold and scaler. Reuse the same client ID, PVC and broker configuration. Keep historic decisions, model versions and evidence. Do not roll back by deleting an Eventhouse table or a locked blob container.

Watch the age of the latest sample per robot, pending journal count and oldest pending time, broker queue capacity, ingestion delay, refused approvals, open cases without an order, false alarms and unreviewed outcomes. Define limits with the site owner. The lab's thresholds are examples, not service objectives.
