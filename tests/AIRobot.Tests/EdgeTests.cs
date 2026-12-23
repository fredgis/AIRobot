using System.Text.Json;
using AIRobot.Edge;

namespace AIRobot.Tests;

public sealed class EdgeTests
{
    private static readonly DateTime Start = new(2027, 1, 2, 12, 0, 0, DateTimeKind.Utc);

    private sealed class Probe(string version = "v1") : IModel
    {
        public string Version => version;
        public double Threshold => 1;
        public int Calls { get; private set; }

        public double Score(double[][] rows)
        {
            ++Calls;
            Assert.Equal(Enumerable.Range(0, 60), rows.Select(row => (int)row[2]));
            return rows[0][0];
        }
    }

    private static Reading[] Minute(int index, string robot = "drill-01", double score = 1) =>
        Enumerable.Range(0, 60).Select(s => new Reading(robot, Start.AddMinutes(index).AddSeconds(s), score, 0.5, s, 10)).ToArray();

    [Fact]
    public void PendingSamplesAndUnacknowledgedWindowsSurviveRestart()
    {
        var path = Path.GetTempFileName();
        try
        {
            var model = new Probe();
            var samples = Minute(0);
            using (var store = new WindowStore(path, model))
            {
                Assert.False(store.Accept(samples[1..].Reverse().ToArray()));
                Assert.False(store.Accept(samples[32]));
                Assert.Null(store.NextPending());
            }
            using (var store = new WindowStore(path, model))
            {
                Assert.True(store.Accept(samples[0]));
                Assert.Equal("drill-01-202701021200", store.NextPending()!.EventId);
            }
            using (var store = new WindowStore(path, model))
            {
                var pending = store.NextPending()!;
                Assert.False(store.Accept(samples));
                Assert.Throws<InvalidDataException>(() => store.Accept(samples[11] with { DrillingSpeed = 100 }));
                Assert.Equal(1, model.Calls);
                store.ConfirmDelivery(pending.EventId);
                store.ConfirmDelivery(pending.EventId);
                Assert.False(store.Accept(samples));
                Assert.Null(store.NextPending());
            }
        }
        finally { File.Delete(path); }
    }

    [Fact]
    public void OnlyTheThirdConsecutiveHighScoreOpensAnIncidentPerRobot()
    {
        using var store = new WindowStore(":memory:", new Probe());
        for (var minute = 0; minute < 8; ++minute)
        {
            store.Accept(Minute(minute, score: minute == 4 ? 0.1 : 1));
            if (minute != 2 && minute < 5)
                store.Accept(Minute(minute, "drill-02"));
        }
        store.Accept(Minute(3));
        using var alerts = new StringWriter();
        Assert.Equal((12, 2), store.Export(TextWriter.Null, alerts));
        var incidents = alerts.ToString().Split(Environment.NewLine, StringSplitOptions.RemoveEmptyEntries)
            .Select(Wire.Read<Incident>).ToArray();
        Assert.Equal(["drill-01-202701021200", "drill-01-202701021205"], incidents.Select(i => i.IncidentId));
        Assert.Equal(Start.AddMinutes(2), incidents[0].WindowStart);
        Assert.Throws<InvalidDataException>(() => store.Accept(Minute(2, "drill-02")));
    }

    [Fact]
    public void AModelChangeDoesNotRescoreHistoryOrContinueAnOldStreak()
    {
        var path = Path.GetTempFileName();
        try
        {
            using (var v1 = new WindowStore(path, new Probe()))
            {
                v1.Accept(Minute(0));
                v1.Accept(Minute(1));
            }
            using var v2 = new WindowStore(path, new Probe("v2"));
            Assert.False(v2.Accept(Minute(0)));
            v2.Accept(Minute(2));
            Assert.Equal((3, 0), v2.Export(TextWriter.Null, TextWriter.Null));
        }
        finally { File.Delete(path); }
    }

    [Fact]
    public void RejectsAmbiguousInputWithoutCommittingIt()
    {
        using var store = new WindowStore(":memory:", new Probe());
        var first = Minute(0)[0];
        Assert.Throws<InvalidDataException>(() => store.Accept(first, first with { DrillingSpeed = 99 }));
        Assert.Throws<InvalidDataException>(() => store.Accept(first with { Timestamp = Start.AddMilliseconds(2) }));
        Assert.Throws<InvalidDataException>(() => store.Accept(first with { DrillingTemperature = double.NaN }));
        Assert.Throws<InvalidDataException>(() => store.Accept(first, first with { RobotId = "another" }));
        Assert.True(store.Accept(Minute(0, score: 2)));
    }

    [Fact]
    public void MqttAcceptsAlignedOpcUaOrFlatInputButRejectsMixedSources()
    {
        const string topic = "airobot/v1/drill-01/readings";
        var sample = Minute(0)[0];
        var flat = JsonSerializer.Serialize(sample, Wire.Json);
        Assert.Equal(sample, MqttGateway.Decode(topic, flat));
        Assert.Throws<JsonException>(() => MqttGateway.Decode(topic, """{"robotId":"drill-01"}"""));
        Assert.Throws<InvalidDataException>(() => MqttGateway.Decode(topic, flat.Replace("drill-01", "drill-02")));
        var tags = Reading.Features.Zip(sample.Measurements()).ToDictionary(t => t.First,
            t => new { Value = t.Second, SourceTimestamp = Start.AddMilliseconds(200) });
        Assert.Equal(sample, MqttGateway.Decode(topic, JsonSerializer.Serialize(tags)));
        tags["drillingSpeed"] = new { Value = 1.0, SourceTimestamp = Start.AddSeconds(1) };
        Assert.Throws<InvalidDataException>(() => MqttGateway.Decode(topic, JsonSerializer.Serialize(tags)));
    }

    [Fact]
    public void BundledNetworkDistinguishesNominalFromDrift()
    {
        using var model = new OnnxModel(Path.Join(AppContext.BaseDirectory, "models"));
        var nominal = Enumerable.Range(0, 60).Select(_ => new[] { 70d, 0.5, 1500, 10 }).ToArray();
        var drift = Enumerable.Range(0, 60).Select(_ => new[] { 79d, 0.87, 1940, 10 }).ToArray();
        Assert.True(model.Score(nominal) < model.Threshold);
        Assert.True(model.Score(drift) >= model.Threshold);
    }
}
