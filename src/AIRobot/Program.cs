using System.Runtime.InteropServices;
using System.Text.Json;
using AIRobot;
using AIRobot.Edge;

try
{
    switch (args)
    {
        case ["edge"]:
            using (var stopping = new CancellationTokenSource())
            using (var term = OperatingSystem.IsWindows() ? null : PosixSignalRegistration.Create(
                       PosixSignal.SIGTERM, ctx => { ctx.Cancel = true; stopping.Cancel(); }))
            using (var model = OpenModel())
            {
                Console.CancelKeyPress += (_, e) => { e.Cancel = true; stopping.Cancel(); };
                try { await MqttGateway.RunAsync(model, stopping.Token); }
                catch (OperationCanceledException) when (stopping.IsCancellationRequested) { }
            }
            return 0;
        case ["simulate" or "replay", ..] when args.Length <= 3:
            using (var csv = File.OpenText(args.ElementAtOrDefault(1) ?? Path.Join("data", "drilling.csv")))
            {
                var readings = Simulator.Read(csv, args.ElementAtOrDefault(2) ?? "drill-01");
                if (args[0] == "simulate")
                {
                    foreach (var reading in readings)
                        Console.WriteLine(JsonSerializer.Serialize(reading, Wire.Json));
                }
                else
                    Replay(readings);
            }
            return 0;
        default:
            Console.WriteLine("""
                AIRobot 2027
                  replay [csv [robot-id]]    Score a recording locally. No network access.
                  simulate [csv [robot-id]]  Write timestamped MQTT input records to stdout.
                  edge                       Connect to the configured site broker using mTLS.
                """);
            return args is [] or ["--help"] ? 0 : 2;
    }
}
catch (Exception ex)
{
    Console.Error.WriteLine($"AIRobot: {ex.Message}");
    return 1;
}

static OnnxModel OpenModel() => new(Environment.GetEnvironmentVariable("AIROBOT_MODELS")
    ?? Path.Join(AppContext.BaseDirectory, "models"));

static void Replay(IEnumerable<Reading> readings)
{
    var folder = Directory.CreateDirectory(Environment.GetEnvironmentVariable("AIROBOT_DEMO_DIR") ?? ".local").FullName;
    using var model = OpenModel();
    using var store = new WindowStore(Path.Join(folder, "replay.db"), model);
    var added = 0;
    foreach (var minute in readings.Chunk(Reading.WindowSize))
    {
        if (minute.Length != Reading.WindowSize || minute.Select(r => r.Timestamp.Second).Distinct().Count() != Reading.WindowSize)
            throw new InvalidDataException("Replay requires all 60 distinct seconds in each UTC minute.");
        if (store.Accept(minute))
            ++added;
    }

    var windows = Path.Join(folder, "windows.jsonl");
    var incidents = Path.Join(folder, "incidents.jsonl");
    var suffix = "." + Path.GetRandomFileName();
    try
    {
        (int Windows, int Incidents) counts;
        using (var scores = new StreamWriter(windows + suffix))
        using (var alerts = new StreamWriter(incidents + suffix))
            counts = store.Export(scores, alerts);
        foreach (var file in new[] { windows, incidents })
        {
            if (!File.Exists(file) || !File.ReadLines(file).SequenceEqual(File.ReadLines(file + suffix)))
                File.Move(file + suffix, file, true);
        }
        Console.WriteLine($"Windows: {counts.Windows} ({added} new). Incidents: {counts.Incidents}.");
    }
    finally
    {
        File.Delete(windows + suffix);
        File.Delete(incidents + suffix);
    }
}
