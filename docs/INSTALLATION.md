# Installation and local replay

You'll need a network connection to clone the repo and download the packages. Once they're on disk, you can disconnect and run the entire example. Run the commands below from the repository root.

## Local console

On Windows, install Python 3.12 with `python` on your PATH and double-click `AIRobot.cmd` in the project folder. Alternatively run `python -m tools.console` from the repository root. Open `http://127.0.0.1:8727` if the browser doesn't open automatically.

In **Local**, select **Run setup**. On Windows x64 the console downloads and verifies a private .NET 10 SDK if needed (about 290 MiB). On other systems install the SDK first. The console restores the locked packages, compiles the gateway, scores the recording and prepares a sample work order. If a step fails, check the run log before retrying. The five steps describe this PC only.

**Start** plays the recording at the selected speed. **Stop** holds the current minute. **Reset** rewinds to midnight without deleting results or changing a work order. **Inspect incident** shows the three high scores that triggered review. Switch signals to compare the drill and coolant temperatures over the same interval. **Recalculate scores** reruns the gateway against the existing journal. It reuses sealed minutes.

**Online** previews the proposed site. **Generate local preview** runs the plan renderer with the example settings and writes five files under `.local/console/plan`. It never signs in, checks a tenant or deploys resources. **To build** marks missing integrations. The remote controls are disabled.

![Online preview with the available configuration files and disabled remote commands](images/cockpit/online.png)

Console files stay in `.local/console`, separate from the command-line example. The launcher reopens a running console. Press Ctrl+C in the terminal that started it to stop the server.

## Prerequisites

| Tool | Needed for |
| --- | --- |
| Git and [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) | Gateway, simulator, ONNX models and C# tests. Install the SDK, not just the runtime. |
| Python 3.12 | Local review, plan generation and optional training. The first two use only the standard library. |
| A writable local filesystem | SQLite, review files and temporary exports. The review writer needs hard links on the same volume. NTFS and ext4 support them. |
| Docker with BuildKit | Optional Linux container smoke test. |
| [Bicep CLI](https://learn.microsoft.com/azure/azure-resource-manager/bicep/install) | Optional offline compilation of the Azure templates. |

The reference path uses 64-bit Windows or Linux on x86-64. Other architectures need compatible native ONNX Runtime and SQLite binaries. Run `dotnet --list-sdks` and `python --version` before troubleshooting a package restore. On systems where the Python executable is `python3`, use that name throughout.

## Run the reference case

```console
git clone https://github.com/fredgis/AIRobot.git
cd AIRobot
dotnet restore AIRobot.slnx --locked-mode
dotnet run -c Release --project src/AIRobot --no-restore -- replay
python -m maintenance.review data/samples/approve.json
```

On an empty demo directory, the last two commands end with:

```text
Windows: 576 (576 new). Incidents: 1.
drill-01-201001010216: approved, created. No requests sent.
```

Run the same two commands again. You should see `0 new` and `unchanged`. Inspect the files before trying another recording:

| Local path | What to inspect |
| --- | --- |
| `.local/replay.db` | Durable per-robot history. It never feeds the live MQTT outbox. |
| `.local/windows.jsonl` | One JSON object per minute, including the original 60 × 4 measurements. |
| `.local/incidents.jsonl` | The trigger at `02:18:00Z`, keyed by the first anomalous minute at `02:16:00Z`. |
| `.local/reviews/drill-01-201001010216.json` | Three evidence windows, two fictional approvers and the conditional HTTP requests. |

```console
python -c "from pathlib import Path; print(Path('.local/incidents.jsonl').read_text())"
python -m maintenance.review data/samples/reject.json --out .local/rejected
python tools/plan.py
```

Compare the files in `.local/reviews` and `.local/rejected`. The refusal has the same sensor evidence, but `workOrder` is `null`. We use separate directories here because the review tool won't replace an approval with a refusal. The last command writes five files to `.local/plan`. Run it again to see `0 changed`.

> [!IMPORTANT]
> The sample uses 2010 timestamps from a simulator. The live KQL rule intentionally ignores this recording. Do not change the timestamps to make it trigger dispatch. Use the [historical query](03-fabric.md#historical-replay) in an isolated test database later.

## Isolate another experiment

Keep a different database for every recording or candidate model you want to compare against existing event IDs. A replay never replaces an earlier score with a new model's score. The default output is `.local` under the current directory.

PowerShell:

```powershell
$env:AIROBOT_DEMO_DIR = '.local\second'
dotnet run -c Release --project src\AIRobot --no-build -- replay data\drilling.csv drill-02
Remove-Item Env:AIROBOT_DEMO_DIR
```

Bash:

```bash
AIROBOT_DEMO_DIR=.local/second dotnet run -c Release --project src/AIRobot --no-build -- replay data/drilling.csv drill-02
```

For a different robot or recording, supply matching review fixtures. The review CLI takes explicit `--events`, `--assets` and `--out` paths. It does not read `AIROBOT_DEMO_DIR`.

## Optional checks and training

Create a virtual environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. Then run:

```console
python -m pip install -r tools/requirements.txt -r ml/inference.txt
dotnet test AIRobot.slnx -c Release --no-restore
python -m unittest discover -s tests
python -m tools.check
```

The last command uses a temporary directory. It replays twice, compares C# scores with Python, validates the JSON contracts and checks the local requests, notebook structure, documentation links and generated plan. [Module 5](05-model-delivery.md) adds the optional training libraries. You do not need a GPU.

## Prepare files without deploying

The [example settings](../infra/example.json) deliberately use invalid DNS names, synthetic GUIDs and a zero digest. They are for inspecting output. Copy the file to `.local/site.json` when a real target is available. Keep credentials out of it.

```console
python tools/plan.py --config .local/site.json --out .local/site-plan
bicep build infra/azure/cloud.bicep --outfile .local/cloud.json
bicep build infra/azure/forwarding.bicep --outfile .local/forwarding.json
```

| Output | Purpose |
| --- | --- |
| `gateway.yaml` | Single writer, persistent volume, read-only TLS mount and a digest-pinned Linux image. |
| `schema.kql` | An additive database script that stops on a command error. |
| `eventstream.json` and `eventstreamProperties.json` | Inspect the expanded routing graph, retention and throughput. |
| `definition.json` | The same two files encoded as Fabric definition parts. It contains no credentials. |
| `cloud.json` and `forwarding.json` | Compiled ARM templates. Compilation neither creates resources nor checks tenant permissions. |

The renderer accepts only its six documented fields. Changing `clientId` updates just `gateway.yaml`. It does not inspect live infrastructure, assign roles or apply changes.

## Site prerequisites

You can stop here if you're running the demo. Before connecting a plant, agree on the following with the people who operate it. Pushing to GitHub won't provision any of these resources.

1. **Plant:** confirm the four tag names, units, UTC source clock, 1 Hz cadence and read-only access. Identify the owner of the safety system. Reserve a unique robot ID and one gateway client ID per site.
2. **Gateway:** provide an Arc-enabled Kubernetes cluster with Azure IoT Operations, an OPC UA asset, a persistent MQTT broker and an X.509 listener. Prepare a persistent block volume and a namespace with image pull access. See [Module 2](02-edge.md).
3. **Azure:** choose the region, resource groups, unique registry and storage account names and approved evidence retention. The [cloud template](../infra/azure/cloud.bicep) requests Premium ACR and Standard LRS Blob Storage with public networking disabled. Provide private network access, DNS and identity roles separately. Test access from the build runner, cluster nodes and archive writer. A hosted connector without a private route will not reach this account.
4. **Fabric:** reserve capacity and a dedicated workspace. Identify the KQL database and its parent Eventhouse separately. Configure the eventstream endpoint, OneLake availability and alert owner as in [Module 3](03-fabric.md).
5. **Operations:** agree on the approval matrix, Dataverse alternate keys, service accounts, work order types, price lists and evidence retrieval. Prepare a non-dispatching test environment. See [Module 4](04-maintenance.md).
6. **Release:** assign responsibility for signing off the model, publishing an immutable image and updating the GitOps repository. Validate recovery before enabling any data flow. See [Operations](OPERATIONS.md).

Budget separately for the site hardware and storage, Azure IoT Operations, Fabric capacity and retention, private networking, registry, Blob storage and Power Platform or Dynamics licensing. The examples prescribe no capacity SKU or retention period.

[Troubleshooting](OPERATIONS.md#troubleshooting) · [Module 1](01-factory.md) · [All guides](README.md)
