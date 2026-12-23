# 01. Factory and simulator

[All guides](README.md) · [Install locally](INSTALLATION.md) · [Next: gateway](02-edge.md)

If the drill gets hotter just as the operator increases the speed, would you change the bit? You'd probably check the friction and coolant temperature first. Those are the four readings we kept from the drilling experiment.

## Examine the recording

[drilling.csv](../data/drilling.csv) contains 34,560 observations generated for the original project. The first is at `2010-01-01 00:00:00`, the last at `09:35:59`. The dates identify simulation time. The migration translates the column names and keeps the original measurements. The simulator interprets these timestamps as UTC.

| CSV or JSON field | First sample | Position in each model row |
| --- | ---: | --- |
| `timestamp` | `2010-01-01T00:00:00Z` | Selects a second in the minute. It is not a model feature. |
| `drillingTemperature` | 70 | 0, temperature at the drill |
| `drillBitFriction` | 0.5 | 1, friction signal |
| `drillingSpeed` | 1500 | 2, drilling speed |
| `liquidCoolingTemperature` | 10 | 3, coolant temperature |

There's a catch if you bring your own data: the recording doesn't document every unit. A speed of `1500` in one controller might read `25` in another if one counts revolutions per minute and the other counts them per second. Check units, scale and operating conditions before interpreting a high score.

After the [first replay](INSTALLATION.md#run-the-reference-case), export the simulated input:

```console
dotnet run -c Release --project src/AIRobot --no-build -- simulate data/drilling.csv drill-01 > .local/readings.jsonl
```

The [simulator](../src/AIRobot/Simulator.cs) writes one [normalized reading](../contracts/reading.schema.json) per line. It uses the source timestamp, not the wall clock, so two runs have the same identities. It does not sleep between samples or connect to a broker.

```json
{
  "robotId": "drill-01",
  "timestamp": "2010-01-01T00:00:00Z",
  "drillingTemperature": 70,
  "drillBitFriction": 0.5,
  "drillingSpeed": 1500,
  "liquidCoolingTemperature": 10
}
```

## Replace the simulator with an OPC UA asset

The .NET process only sees MQTT messages. Azure IoT Operations reads the programmable logic controller (PLC) through its OPC UA connector. To replace the CSV, match what arrives at the broker:

1. Ask the controls engineer to identify the read-only nodes and their source clock. Select the four field names above as dataset aliases. Preserve the exact capitalization.
2. Configure the data source to publish **one complete dataset every second**, including unchanged values. A change-only stream cannot fill the window. Do not join unrelated tag updates by broker arrival time.
3. Choose a stable site-qualified `robotId`. The gateway accepts 1 to 48 lowercase ASCII letters, digits and hyphens, starting with a letter or digit. Never reuse an ID for a different asset.
4. Map the dataset to `airobot/v1/<robotId>/readings` at QoS 1. Give the connector publish access to that robot's input only. Keep output on the separate `windows` topic.
5. Compare a captured payload against [opcua.json](../samples/opcua.json). The supported tag shape has numeric `Value`, UTC `SourceTimestamp` and optionally an integer `StatusCode` of zero. All four timestamps must land in the same UTC second. For another connector format, normalize upstream or add a tested adapter.

The gateway derives the robot ID from the topic for OPC UA datasets. A normalized message instead carries its own ID, which must match the topic. A nonzero quality code, missing tag, mixed second or invalid number cannot silently turn into zero.

## Bring your own CSV

The replay parser expects the exact English header, a comma separator, decimal points and `yyyy-MM-dd HH:mm:ss` timestamps. Use one robot per file. Start on a minute boundary, keep minutes chronological and include every second once. The gateway can sort samples within a minute. It does not invent missing readings. A partial final minute fails the CSV rehearsal rather than producing a misleading score.

```console
dotnet run -c Release --project src/AIRobot --no-build -- replay data/drilling.csv line2-drill-07
```

Use a [separate output directory](INSTALLATION.md#isolate-another-experiment) for independent experiments. If you reuse a database for another robot, the exported files contain **both** histories.

## Confirm the handoff

The first window for `drill-01` should have `eventId` equal to `drill-01-201001010000`. Its first `samples` row should be `[70, 0.5, 1500, 10]`. Use this check before diagnosing any model change. A swapped column can still have the correct tensor dimensions.

Reference: [Azure IoT Operations](https://learn.microsoft.com/azure/iot-operations/overview-iot-operations).
