using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace AIRobot;

public static class Wire
{
    public static readonly JsonSerializerOptions Json = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    public static T Read<T>(string json) where T : class =>
        JsonSerializer.Deserialize<T>(json, Json) ?? throw new JsonException("Expected a JSON object.");
}

public sealed record Reading(string RobotId, DateTime Timestamp, double DrillingTemperature,
    double DrillBitFriction, double DrillingSpeed, double LiquidCoolingTemperature)
{
    public const int WindowSize = 60;
    public static readonly string[] Features =
        ["drillingTemperature", "drillBitFriction", "drillingSpeed", "liquidCoolingTemperature"];

    public double[] Measurements()
    {
        if (!Regex.IsMatch(RobotId, @"\A[a-z0-9][a-z0-9-]{0,47}\z", RegexOptions.CultureInvariant))
            throw new InvalidDataException("Use a lowercase, globally unique robot ID (1-48 letters, digits or hyphens).");
        if (Timestamp.Kind != DateTimeKind.Utc || Timestamp.Ticks % TimeSpan.TicksPerSecond != 0)
            throw new InvalidDataException("Readings must be aligned to whole UTC seconds.");
        double[] row = [DrillingTemperature, DrillBitFriction, DrillingSpeed, LiquidCoolingTemperature];
        if (!row.All(double.IsFinite))
            throw new InvalidDataException("All four measurements must be finite.");
        return row;
    }
}

public sealed record Window(int SchemaVersion, string EventId, string RobotId, DateTime WindowStart,
    string ModelVersion, double Score, double Threshold, int Streak, string? EpisodeId, double[][] Samples)
{
    public static string Key(string robot, DateTime minute) =>
        string.Create(CultureInfo.InvariantCulture, $"{robot}-{minute:yyyyMMddHHmm}");
}

public sealed record Incident(string IncidentId, string EventId, string RobotId, DateTime WindowStart,
    string ModelVersion, double Score, double Threshold)
{
    public const int TriggerLength = 3;

    public static Incident? From(Window window) =>
        window is { Streak: TriggerLength, EpisodeId: not null } && window.Score >= window.Threshold
            ? new(window.EpisodeId, window.EventId, window.RobotId, window.WindowStart,
                window.ModelVersion, window.Score, window.Threshold)
            : null;
}
