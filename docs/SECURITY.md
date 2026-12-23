# Security and responsible use

AIRobot is a maintenance reference project. The robot controller retains responsibility for interlocks, safe stops and operating limits. Do not connect model output, an alert or an AI recommendation to an actuator.

## Trust and access

| Identity | Intended access | Exclude |
| --- | --- | --- |
| OPC UA connector | Read the four approved tags and publish the assigned robot's readings. | Control methods, writes to the controller and unrelated equipment. |
| Gateway client | Subscribe to assigned readings, publish scored windows, write its own volume. | Broker administration, ERP, Azure subscription and business approvals. |
| IoT Operations extension | Deliver to the reviewed Fabric custom endpoint with a managed identity. | Shared tenant credentials. Use a dedicated receiving workspace given the workspace role requirement. |
| Analytics reader | Read curated windows and the necessary service outcomes. | Secrets, approval authority and operational writes. |
| Approval flow | Claim cases, read the evidence, collect authenticated responses and conditionally create approved work orders. | Model promotion, changes to retention, and the ability to approve on behalf of a person. |
| Archive writer | Create and verify evidence at the dedicated container. | Changing or unlocking retention policy. |
| Build and site identities | A dedicated release identity can publish approved images. The cluster needs pull access only. | Push permissions on the site and cloud credentials in verification CI. |

Use a separate identity and network path for each responsibility. Configure private routing and DNS for the registry and archive. The supplied Azure template disables public network access. Decide how the approval flow reaches private storage before provisioning it. A managed identity does not create that route.

## Protect the data

* Provision TLS material from the site's trusted secret store. Mount it read-only. Never check in a private key, broker password, SAS, tenant export, real asset registry, `.env` file or a notebook with connection output.
* Treat sample credentials and certificates in the historic repository as public. Revoke anything reused outside the old lab and issue fresh credentials. Do not copy them to a new cluster.
* Treat telemetry and work orders as operationally sensitive. Restrict the notebook, local SQLite volume, Dataverse shortcuts, exported files and backups. The journal does not add its own encryption layer. Use encrypted disks and restrict filesystem access.
* Keep approver and technician details out of general-purpose dashboards. Verify retention and deletion obligations before locking an evidence policy. A lock cannot be undone like an application configuration change.
* Model hashes catch mismatched files. They do not establish who approved a change. Review the source and provenance before loading any third-party model. Pin the approved image digest and keep a known-good recovery version.

## Report a concern privately

Use the repository's [Security tab](https://github.com/fredgis/AIRobot/security) to contact the maintainers privately if private reporting is available. Otherwise contact the repository owner through their [GitHub profile](https://github.com/fredgis) to arrange a private channel. Do not put sensitive details, customer data or credentials in public issues. Include the affected commit, module and impact, using a non-sensitive example.
