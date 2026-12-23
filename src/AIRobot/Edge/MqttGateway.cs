using System.Security.Cryptography.X509Certificates;
using System.Text.Json;
using System.Text.Json.Serialization;
using MQTTnet;
using MQTTnet.Formatter;
using MQTTnet.Protocol;

namespace AIRobot.Edge;

public static class MqttGateway
{
    private sealed record Tag(
        [property: JsonPropertyName("Value")] double Value,
        [property: JsonPropertyName("SourceTimestamp")] DateTime SourceTimestamp,
        [property: JsonPropertyName("StatusCode")] int? StatusCode = null);

    public static Reading Decode(string topic, string payload)
    {
        if (topic.Split('/') is not ["airobot", "v1", var robot, "readings"])
            throw new InvalidDataException("Unexpected MQTT topic.");
        using var message = JsonDocument.Parse(payload);
        var raw = message.RootElement;
        if (raw.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Expected a reading or an OPC UA dataset.");
        var reading = raw.TryGetProperty("robotId", out _)
            ? raw.Deserialize<Reading>(Wire.Json)!
            : FromOpcUa(robot, raw);
        reading.Measurements();
        if (robot != reading.RobotId)
            throw new InvalidDataException("Topic and robot ID do not match.");
        return reading;
    }

    private static Reading FromOpcUa(string robot, JsonElement raw)
    {
        var tags = Reading.Features.Select(name => raw.TryGetProperty(name, out var value) &&
            value.Deserialize<Tag>(Wire.Json) is { } tag ? tag : throw new InvalidDataException($"Missing OPC UA tag: {name}.")).ToArray();
        var second = tags[0].SourceTimestamp.Ticks / TimeSpan.TicksPerSecond;
        if (tags.Any(t => t.SourceTimestamp.Kind != DateTimeKind.Utc || t.StatusCode is not (null or 0) ||
                          t.SourceTimestamp.Ticks / TimeSpan.TicksPerSecond != second))
            throw new InvalidDataException("Expected four good OPC UA samples from one UTC second.");
        return new Reading(robot, new DateTime(second * TimeSpan.TicksPerSecond, DateTimeKind.Utc),
            tags[0].Value, tags[1].Value, tags[2].Value, tags[3].Value);
    }

    public static async Task RunAsync(IModel model, CancellationToken stopping)
    {
        static string Required(string key) => Environment.GetEnvironmentVariable(key) is { Length: > 0 } value
            ? value : throw new InvalidOperationException($"Set {key} before starting the MQTT gateway.");

        var tls = Required("AIROBOT_TLS_DIR");
        using var certificate = X509Certificate2.CreateFromPemFile(Path.Join(tls, "tls.crt"), Path.Join(tls, "tls.key"));
        var roots = new X509Certificate2Collection();
        roots.ImportFromPemFile(Path.Join(tls, "ca.crt"));
        if (roots.Count == 0)
            throw new InvalidDataException("The broker CA bundle is empty.");
        var options = new MqttClientOptionsBuilder()
            .WithTcpServer(Required("AIROBOT_MQTT_HOST"), 8883)
            .WithClientId(Required("AIROBOT_MQTT_CLIENT_ID"))
            .WithProtocolVersion(MqttProtocolVersion.V500)
            .WithCleanStart(false).WithSessionExpiryInterval(86400).WithReceiveMaximum(1)
            .WithTlsOptions(b => b.UseTls().WithTrustChain(roots).WithClientCertificates(new[] { certificate }))
            .Build();

        var state = Directory.CreateDirectory(Required("AIROBOT_STATE_DIR"));
        using var store = new WindowStore(Path.Join(state.FullName, "gateway.db"), model);
        var factory = new MqttClientFactory();
        using var client = factory.CreateMqttClient();
        var failure = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        client.ApplicationMessageReceivedAsync += async message =>
        {
            message.AutoAcknowledge = false;
            try
            {
                var packet = message.ApplicationMessage;
                Reading reading;
                try
                {
                    reading = Decode(packet.Topic, packet.ConvertPayloadToString());
                }
                catch (Exception ex) when (ex is JsonException or InvalidDataException)
                {
                    Console.Error.WriteLine("Discarded malformed telemetry or topic mismatch.");
                    await message.AcknowledgeAsync(stopping);
                    return;
                }
                store.Accept(reading);
                await message.AcknowledgeAsync(stopping);
            }
            catch (Exception ex)
            {
                // Do not acknowledge state, scoring or disk failures. Resume the session after restart.
                failure.TrySetException(ex);
            }
        };

        await client.ConnectAsync(options, stopping);
        var subscription = factory.CreateSubscribeOptionsBuilder()
            .WithTopicFilter(f => f.WithTopic("airobot/v1/+/readings").WithAtLeastOnceQoS()).Build();
        var subscribed = await client.SubscribeAsync(subscription, stopping);
        if (subscribed.Items.Single().ResultCode != MqttClientSubscribeResultCode.GrantedQoS1)
            throw new IOException("The broker did not grant QoS 1 for readings.");
        while (!stopping.IsCancellationRequested)
        {
            if (failure.Task.IsCompleted)
                await failure.Task;
            if (!client.IsConnected)
                throw new IOException("MQTT disconnected. Restart the gateway with the same client ID and volume.");
            if (store.NextPending() is not { } window)
            {
                await Task.WhenAny(failure.Task, Task.Delay(500, stopping));
                continue;
            }

            var message = new MqttApplicationMessageBuilder()
                .WithTopic($"airobot/v1/{window.RobotId}/windows")
                .WithPayload(JsonSerializer.SerializeToUtf8Bytes(window, Wire.Json))
                .WithContentType("application/json")
                .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce).Build();
            var ack = await client.PublishAsync(message, stopping);
            if (ack.ReasonCode != MqttClientPublishReasonCode.Success)
                throw new IOException($"Window delivery not confirmed: {ack.ReasonCode}.");
            store.ConfirmDelivery(window.EventId);
        }
    }
}
