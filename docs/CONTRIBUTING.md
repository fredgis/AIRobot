# Contributing to AIRobot

Use a branch and a pull request. Keep each change tied to a behavior you can demonstrate with simulated readings. A contributor does not need access to a Microsoft tenant.

## Set up a working copy

Follow [Installation](INSTALLATION.md) for the .NET 10 SDK and Python 3.12 environment. Run from the repository root:

```console
dotnet restore AIRobot.slnx --locked-mode
dotnet format AIRobot.slnx --no-restore --verify-no-changes
dotnet test AIRobot.slnx -c Release --no-restore
python -m pip install -r tools/requirements.txt -r ml/inference.txt
ruff check maintenance ml tools tests
ruff format --check maintenance ml tools tests
python -m unittest discover -s tests
python -m tools.check
```

`tools.check` requires the Release build produced by `dotnet test`. It uses a fresh temporary directory. It never reads your production configuration. Install `ml/requirements.txt` only for [candidate training](05-model-delivery.md). If you intentionally change NuGet dependencies, regenerate and review both lock files before restoring in locked mode.

## Where changes belong

| Concern | Edit | Exercise |
| --- | --- | --- |
| Sensor format or feature ordering | `contracts`, `src/AIRobot/Telemetry.cs`, `Simulator.cs` and the MQTT adapter | Test both normalized and OPC UA inputs, missing fields and malformed timestamps. |
| Journal or threshold logic | `src/AIRobot/Edge`, `fabric/eventhouse` | Include duplicate samples, restart before acknowledgment, time gaps and at least two robots. |
| Business rules | `maintenance`, `samples` and the incident contract | Include refused, incomplete and repeated decisions. Never use real customer lookups. |
| Model | `ml`, `fabric/notebooks` and `models` | Demonstrate cross-runtime parity, report the evaluation interval and document a rollback. |
| Infrastructure or Eventstream | `infra`, `fabric/eventstream` and `tools/plan.py` | Compile both Bicep files and render twice. Review the diff. A dry run must not need Azure credentials. |

## Documentation and images

Write in English. Keep the README short and the walkthrough in `docs`. When a command or output changes, rerun the exact example and update the relevant guide. Use relative links so a fork works without a website.

Edit [the two-page source](diagrams/AIRobot-2027.drawio) in draw.io. The detailed page locates the factory at the lower left. Blue denotes detection and response, green denotes analytics and feedback, purple dashes denote software delivery. Keep the text labels so color is not the only cue.

Export the detailed page as `images/architecture.png` and the overview as `images/overview.png`, each at 4,320 × 2,430. Include the editable source in the PNG. Check both page names after reopening the image. For a wide drawing, use SVG as an intermediate if your desktop exporter clips the right edge. Do not capture a screenshot of the editor.

The [banner source](images/banner.svg) uses the dark teal background and left-aligned lettering of [FabricPRA](https://github.com/fredgis/FabricPRA). Its illustration follows the robot, the signal and the service decision. Keep the large white title and space between these three objects when exporting `images/banner.png` at 2,073 × 455. Use short, colored Mermaid diagrams for additional flows and render them before submitting.

## Submit a change

Describe the problem, the observable result before and after the change and what happens on a second run. For an intended contract change, document how old events and models are handled. Strip notebook outputs. Do not commit build products, approval exports, service endpoints or secrets. The [verification workflow](../.github/workflows/verify.yml) builds and tests only. Deployment requires a separate decision.

Use [issues](https://github.com/fredgis/AIRobot/issues/new) for reproducible bugs or proposals. Follow [Security](SECURITY.md) for sensitive reports. Contributions use the repository's [MIT license](../LICENSE).
