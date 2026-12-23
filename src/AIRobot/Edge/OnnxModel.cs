using System.Security.Cryptography;
using Microsoft.ML.OnnxRuntime;

namespace AIRobot.Edge;

public interface IModel
{
    string Version { get; }
    double Threshold { get; }
    double Score(double[][] samples);
}

public sealed class OnnxModel : IModel, IDisposable
{
    private sealed record Manifest(string Version, double Threshold, string[] Features, int Samples,
        string ScalerSha256, string ModelSha256);

    private readonly InferenceSession scaler;
    private readonly InferenceSession model;
    private readonly RunOptions run = new();
    public string Version { get; }
    public double Threshold { get; }

    public OnnxModel(string directory)
    {
        var manifest = Wire.Read<Manifest>(File.ReadAllText(Path.Join(directory, "manifest.json")));
        if (manifest.Samples != Reading.WindowSize || !manifest.Features.SequenceEqual(Reading.Features) ||
            string.IsNullOrWhiteSpace(manifest.Version) || !double.IsFinite(manifest.Threshold) || manifest.Threshold <= 0)
            throw new InvalidDataException("Invalid model contract, version or threshold.");
        Version = manifest.Version;
        Threshold = manifest.Threshold;
        var standardizer = Load("pipeline_std.onnx", manifest.ScalerSha256);
        var network = Load("model_final.onnx", manifest.ModelSha256);
        using var options = new SessionOptions { IntraOpNumThreads = 1, InterOpNumThreads = 1 };
        scaler = new InferenceSession(standardizer, options);
        try
        {
            model = new InferenceSession(network, options);
        }
        catch
        {
            scaler.Dispose();
            throw;
        }

        byte[] Load(string name, string hash)
        {
            var bytes = File.ReadAllBytes(Path.Join(directory, name));
            if (!string.Equals(Convert.ToHexString(SHA256.HashData(bytes)), hash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException($"{name} does not match the model manifest.");
            return bytes;
        }
    }

    public double Score(double[][] samples)
    {
        if (samples.Length != Reading.WindowSize || samples.Any(row => row.Length != Reading.Features.Length))
            throw new InvalidDataException("Expected a 60 × 4 window.");
        var batch = samples.SelectMany(row => row).ToArray();
        using var input = OrtValue.CreateTensorValueFromMemory(batch, [Reading.WindowSize, Reading.Features.Length]);
        using var normalized = scaler.Run(run, scaler.InputNames, [input], scaler.OutputNames);
        var values = normalized.Single().GetTensorDataAsSpan<float>().ToArray();
        using var tensor = OrtValue.CreateTensorValueFromMemory(values, [1, Reading.WindowSize, Reading.Features.Length]);
        using var result = model.Run(run, model.InputNames, [tensor], model.OutputNames);
        var predicted = result.Single().GetTensorDataAsSpan<float>();
        if (predicted.Length != batch.Length)
            throw new InvalidDataException("Unexpected reconstruction size.");
        double error = 0;
        for (var i = 0; i < values.Length; ++i)
            error += Math.Abs(values[i] - predicted[i]);
        if (!double.IsFinite(error))
            throw new InvalidDataException("Non-finite model output. No score published.");
        return error / values.Length;
    }

    public void Dispose()
    {
        model.Dispose();
        scaler.Dispose();
        run.Dispose();
    }
}
