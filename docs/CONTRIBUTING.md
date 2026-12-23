# Contributing to AIRobot

You don't need a Microsoft tenant to contribute. Start a branch and include a small example in your pull request. For a scoring change, tell us which minute of the recording to look at and what you expected the drill to do.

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
| Business rules | `maintenance`, `data/samples` and the incident contract | Include refused, incomplete and repeated decisions. Never use real customer lookups. |
| Model | `ml`, `fabric/notebooks` and `models` | Demonstrate cross-runtime parity, report the evaluation interval and document a rollback. |
| Infrastructure or Eventstream | `infra`, `fabric/eventstream` and `tools/plan.py` | Compile both Bicep files and render twice. Review the diff. A dry run must not need Azure credentials. |

## Documentation and images

Write in English. Keep the README short and the walkthrough in `docs`. When a command or output changes, rerun the exact example and update the relevant guide. Use relative links so a fork works without a website.

Edit [the two-page source](diagrams/AIRobot-2027.drawio) in draw.io. The detailed page locates the factory at the lower left. Blue denotes detection and response, green denotes analytics and feedback, purple dashes denote software delivery. Keep the text labels so color is not the only cue.

Export the detailed page as `images/architecture.png` and the overview as `images/overview.png`, each at 4,320 × 2,430. Include the editable source in the PNG. Check both page names after reopening the image. For a wide drawing, use SVG as an intermediate if your desktop exporter clips the right edge. Do not capture a screenshot of the editor.

The [banner source](images/banner.svg) uses the dark teal background and left-aligned lettering of [FabricPRA](https://github.com/fredgis/FabricPRA). Its illustration follows the robot, the signal and the service decision. Keep the large white title and space between these three objects when exporting `images/banner.png` at 2,073 × 455. Use short, colored Mermaid diagrams for additional flows and render them before submitting.

## Submit a change

Show the result before your change, after it and on a second run. If the wire format changes, explain what happens when a gateway sends an older event or loads an older model. Clear notebook outputs and leave local builds, approval exports, private endpoints and secrets out of Git. The [verification workflow](../.github/workflows/verify.yml) won't deploy your branch.

Use [issues](https://github.com/fredgis/AIRobot/issues/new) for reproducible bugs or proposals. Follow [Security](SECURITY.md) for sensitive reports. Contributions use the repository's [MIT license](../LICENSE).
