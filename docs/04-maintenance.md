# 04. Approval, evidence and Field Service

[Fabric](03-fabric.md) · [All guides](README.md) · [Next: model delivery](05-model-delivery.md)

If a dispatcher has already assigned a technician, a second copy of the alert shouldn't put another job on the schedule. Both copies carry the time the drill first went above threshold. That timestamp and the robot ID identify the case, however many times the flow runs.

## Compare two decisions offline

Run the [recording](INSTALLATION.md#run-the-reference-case) first. The assets, approver names and GUIDs in `data/samples` are fictional. The [review processor](../maintenance/review.py) does not authenticate humans or transmit HTTP requests.

```console
python -m maintenance.review data/samples/approve.json
python -m maintenance.review data/samples/approve.json
python -m maintenance.review data/samples/reject.json --out .local/rejected
```

Inspect `drill-01-201001010216.json` under `.local/reviews` and `.local/rejected`. Both include the original three 60 × 4 windows, model version, threshold and timestamped votes. Only the approved record contains a proposed Field Service request. The tool writes a complete file under a temporary name, then creates a hard link to the final name. An identical retry returns `unchanged`. A conflicting decision fails without overwriting anything.

Try a negative case: remove the manufacturer's response in a **local copy** of [approve.json](../data/samples/approve.json). The [asset policy](../data/samples/assets.json) marks this drill critical. One affirmative vote cannot authorize the order. A rejection, however, can end the review immediately.

> [!IMPORTANT]
> Local files are editable by anyone who controls the computer. The hard link protects against concurrent writers, not an administrator. Production approvals require authenticated identities, and immutable retention requires a separately locked storage policy.

## Decision rules

```mermaid
flowchart TD
    alert["Activator: incident ID"] --> claim{"New claim?"}
    claim -->|No| resume["Read existing state"]
    claim -->|Yes| evidence["Verify all three windows"]
    evidence --> plant{"Plant decision"}
    plant -->|Approve| critical{"Critical asset?"}
    critical -->|Yes| oem{"Manufacturer decision"}
    critical -->|No| approved["Archive approval"]
    oem -->|Approve| approved
    oem -->|Reject| rejected["Archive refusal"]
    plant -->|Reject| rejected
    approved --> order["Create work order once"]
    order --> report["Technician records findings"]
    classDef event fill:#E4F1FF,stroke:#096BAF,color:#163B5B
    classDef gate fill:#F1EBFF,stroke:#7151A4,color:#45296F
    classDef success fill:#DBF6EB,stroke:#057569,color:#074C40
    classDef stop fill:#FEEBDF,stroke:#B34F17,color:#712A08
    class alert,resume,evidence event
    class claim,plant,critical,oem gate
    class approved,order,report success
    class rejected stop
```

Blue boxes show the case and its evidence. Purple diamonds mark decisions. Green follows an approved job, while orange ends the review without an order. Arrow labels show which answer takes each branch.

Look up criticality in the plant's asset register. For a critical drill, the plant supervisor and the manufacturer must be different people. If the manufacturer says no, archive the refusal. If they haven't replied, keep the case open and escalate it on timeout. Reject unknown or repeated voters and any decision dated before the evidence was complete.

## Map this to Power Automate

Use the [incident schema](../contracts/incident.schema.json) for the trigger and compare your flow's output with the local JSON files. You'll need to create the flow in your own tenant, where you can choose its owner, connections, approval group and Dataverse solution.

1. Create an `air_maintenancecase` table for claims with a text `air_incidentid` alternate key, status, trigger event ID, approval reference, evidence URI and work order reference. Use a separate `air_incidentid` alternate key on `msdyn_workorder`. Allow at least 61 characters. Wait for both indexes to become active before testing concurrent triggers.
2. Configure an Activator custom action using the seven fields in the incident schema. Validate the robot ID and time before composing any OData URL. Map the robot to an approved asset, its named approvers, service account, price list and work order type. Do not accept these lookups from the event.
3. Claim the case with a conditional create on its alternate key. Only the flow instance that created the case may start an approval. A duplicate reads the existing status. A scheduled recovery process, not a second incoming alert, should resume a stalled case using a conditional state update and the recorded approval reference.
4. Query the three windows ending with `windowStart` using `ScoredWindows` and the incident ID. Require exactly the expected three distinct event IDs, consecutive minutes and streaks 1, 2 and 3. Reject input conflicts. Do not trust a submitted score alone.
5. Ask the plant reviewer. If the asset is critical and the plant agrees, request the manufacturer's independent sign-off. Record the authenticated identities, times and outcomes. For parallel voting use **Everyone must approve**. Persist the approval reference before waiting.
6. For either final outcome, archive the complete evidence. After a verified archive write, a positive outcome may create the work order. Record its ID in the claim. Send the technician the existing order, not another alert. A negative outcome closes the case without an order.

## Retrying the external writes

| Destination | Conditional operation | If the resource already exists |
| --- | --- | --- |
| Dataverse claim | `PATCH air_maintenancecases(air_incidentid='<id>')`, `If-None-Match: *` | Retrieve the record and check status. Never issue another approval just because a run timed out. |
| Evidence | `PUT decisions/<id>.json` with `If-None-Match: *` and `x-ms-blob-type: BlockBlob` | Compare the existing decision, trigger data and model version. A conflict needs an operator. |
| Field Service | `PATCH msdyn_workorders(air_incidentid='<id>')` with `If-None-Match: *` | Retrieve by key and verify the asset and order context. Preserve the technician's later changes. |

These paths assume the example publisher prefix and entity set names. Check your Dataverse metadata. A `412 Precondition Failed` signals a failed precondition; it is **not by itself proof of a successful retry**. Re-read and compare before acknowledging success. Use the same keys after connection loss. If approval creation itself has an ambiguous outcome, inspect the provider's run history before attempting a new approval.

The sample order binds `msdyn_serviceaccount`, `msdyn_workordertype` and `msdyn_pricelist`, with status `690970000` (unscheduled). Check any additional required fields in the target organization. The dispatcher uses Field Service scheduling; this sample never books a resource. If the intervention requires inventory, pass the existing order and a stable line ID to the ERP integration. A retried stock reservation must not create a new purchase.

## Return the result

Have the technician record `air_diagnosis` as `confirmed` or `falseAlarm`, plus the actual findings. Keep `air_incidentid` on the work order and expose those columns to Fabric. A pending diagnosis is unknown. A rejected request does not imply a false alarm. [Module 5](05-model-delivery.md) uses a fictional service report to demonstrate the join.

## References

[Activator custom actions](https://learn.microsoft.com/fabric/real-time-intelligence/data-activator/activator-trigger-power-automate-flows) · [Approval types](https://learn.microsoft.com/power-automate/get-started-approvals) · [Dataverse conditional operations](https://learn.microsoft.com/power-apps/developer/data-platform/webapi/perform-conditional-operations-using-web-api) · [Field Service work orders](https://learn.microsoft.com/dynamics365/field-service/create-work-order-api-example) · [Blob immutability](https://learn.microsoft.com/azure/storage/blobs/immutable-storage-overview).
