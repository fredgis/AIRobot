using Microsoft.Data.Sqlite;
using System.Text.Json;

namespace AIRobot.Edge;

public sealed class WindowStore : IDisposable
{
    private readonly IModel model;
    private readonly SqliteConnection db;
    private readonly Lock gate = new();

    public WindowStore(string path, IModel model)
    {
        this.model = model;
        db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = path, Pooling = false }.ToString());
        db.Open();
        using var initialize = Command("""
            PRAGMA journal_mode = WAL;
            PRAGMA synchronous = FULL;
            CREATE TABLE IF NOT EXISTS partial (
                robot TEXT NOT NULL, minute INTEGER NOT NULL, samples TEXT NOT NULL,
                PRIMARY KEY(robot, minute));
            CREATE TABLE IF NOT EXISTS windows (
                id TEXT PRIMARY KEY, robot TEXT NOT NULL, minute INTEGER NOT NULL,
                payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0,
                UNIQUE(robot, minute));
            CREATE INDEX IF NOT EXISTS pending ON windows(minute, robot) WHERE delivered = 0;
            """);
        initialize.ExecuteNonQuery();
    }

    private SqliteCommand Command(string sql, SqliteTransaction? transaction = null,
        params (string Key, object Value)[] args)
    {
        var command = db.CreateCommand();
        command.CommandText = sql;
        command.Transaction = transaction;
        foreach (var (key, value) in args)
            command.Parameters.AddWithValue(key, value);
        return command;
    }

    public bool Accept(params Reading[] batch)
    {
        if (batch.Length == 0)
            throw new ArgumentException("At least one reading is required.", nameof(batch));
        var robot = batch[0].RobotId;
        var start = batch[0].Timestamp.AddSeconds(-batch[0].Timestamp.Second);
        var id = Window.Key(robot, start);
        lock (gate)
        {
            using var tx = db.BeginTransaction();
            using var existing = Command("SELECT payload FROM windows WHERE id=$id", tx, ("$id", id));
            using var pending = Command("SELECT samples FROM partial WHERE robot=$r AND minute=$m", tx,
                ("$r", robot), ("$m", start.Ticks));
            var completed = existing.ExecuteScalar() as string;
            double[]?[] samples = completed != null ? Wire.Read<Window>(completed).Samples :
                pending.ExecuteScalar() is string json ? Wire.Read<double[]?[]>(json) : new double[Reading.WindowSize][];
            foreach (var reading in batch)
            {
                var row = reading.Measurements();
                var second = reading.Timestamp.Second;
                if (reading.RobotId != robot || reading.Timestamp.AddSeconds(-second) != start)
                    throw new InvalidDataException("A batch must belong to one robot and one UTC minute.");
                if (samples[second] is { } previous && !previous.SequenceEqual(row))
                    throw new InvalidDataException($"Conflicting readings for {id} at second {second}.");
                samples[second] = row;
            }
            if (completed != null)
                return false;

            using var recent = Command("SELECT payload FROM windows WHERE robot=$r ORDER BY minute DESC LIMIT 1", tx, ("$r", robot));
            var last = recent.ExecuteScalar() is string payload ? Wire.Read<Window>(payload) : null;
            if (last?.WindowStart >= start)
                throw new InvalidDataException($"Late reading behind the last sealed window for {robot}.");

            if (samples.Contains(null))
            {
                using var save = Command("""
                    INSERT INTO partial VALUES ($r, $m, $s)
                    ON CONFLICT(robot, minute) DO UPDATE SET samples=excluded.samples
                    """, tx, ("$r", robot), ("$m", start.Ticks), ("$s", JsonSerializer.Serialize(samples, Wire.Json)));
                save.ExecuteNonQuery();
                tx.Commit();
                return false;
            }

            var full = samples.Select(row => row!).ToArray();
            var score = model.Score(full);
            var continues = last is { Streak: > 0 } && last.WindowStart.AddMinutes(1) == start &&
                last.ModelVersion == model.Version && last.Threshold == model.Threshold;
            var streak = score < model.Threshold ? 0 : continues ? last!.Streak + 1 : 1;
            var episode = streak == 0 ? null : continues ? last!.EpisodeId : id;
            var window = new Window(1, id, robot, start, model.Version, score, model.Threshold, streak, episode, full);

            // The window is also its outbox record. A crash cannot commit a score without its publish intent.
            using var insert = Command("INSERT INTO windows(id, robot, minute, payload) VALUES ($id, $r, $m, $p)", tx,
                ("$id", id), ("$r", robot), ("$m", start.Ticks), ("$p", JsonSerializer.Serialize(window, Wire.Json)));
            insert.ExecuteNonQuery();
            using var clear = Command("DELETE FROM partial WHERE robot=$r AND minute<=$m", tx,
                ("$r", robot), ("$m", start.Ticks));
            clear.ExecuteNonQuery();
            using var trim = Command("DELETE FROM windows WHERE robot=$r AND delivered=1 AND minute<$before", tx,
                ("$r", robot), ("$before", start.Ticks - TimeSpan.FromDays(7).Ticks));
            trim.ExecuteNonQuery();
            tx.Commit();
            return true;
        }
    }

    public Window? NextPending()
    {
        lock (gate)
        {
            using var next = Command("SELECT payload FROM windows WHERE delivered=0 ORDER BY minute,robot LIMIT 1");
            return next.ExecuteScalar() is string payload ? Wire.Read<Window>(payload) : null;
        }
    }

    public void ConfirmDelivery(string id)
    {
        lock (gate)
        {
            using var update = Command("UPDATE windows SET delivered=1 WHERE id=$id AND delivered=0", null, ("$id", id));
            update.ExecuteNonQuery();
        }
    }

    public (int Windows, int Incidents) Export(TextWriter windows, TextWriter incidents)
    {
        lock (gate)
        {
            using var all = Command("SELECT payload FROM windows ORDER BY minute, robot");
            using var rows = all.ExecuteReader();
            var counts = (Windows: 0, Incidents: 0);
            while (rows.Read())
            {
                var json = rows.GetString(0);
                windows.WriteLine(json);
                ++counts.Windows;
                if (Incident.From(Wire.Read<Window>(json)) is { } incident)
                {
                    incidents.WriteLine(JsonSerializer.Serialize(incident, Wire.Json));
                    ++counts.Incidents;
                }
            }
            return counts;
        }
    }

    public void Dispose() => db.Dispose();
}
