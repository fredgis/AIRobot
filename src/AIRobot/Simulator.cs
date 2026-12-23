using System.Globalization;

namespace AIRobot;

public static class Simulator
{
    public static IEnumerable<Reading> Read(TextReader source, string robotId)
    {
        if (source.ReadLine() != "timestamp," + string.Join(',', Reading.Features))
            throw new InvalidDataException("The CSV header does not match the four model inputs.");

        var line = 1;
        while (source.ReadLine() is { } row)
        {
            ++line;
            var fields = row.Split(',');
            if (fields.Length != 5 || !DateTime.TryParseExact(fields[0], "yyyy-MM-dd HH:mm:ss",
                CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out var timestamp))
                throw new InvalidDataException($"Invalid CSV record at line {line}.");

            double Metric(int index) => double.TryParse(fields[index], NumberStyles.Float,
                CultureInfo.InvariantCulture, out var value) && double.IsFinite(value)
                    ? value : throw new InvalidDataException($"Invalid measurement at line {line}, field {index}.");

            var reading = new Reading(robotId, timestamp, Metric(1), Metric(2), Metric(3), Metric(4));
            reading.Measurements();
            yield return reading;
        }
        if (line == 1)
            throw new InvalidDataException("No readings in the CSV.");
    }
}
