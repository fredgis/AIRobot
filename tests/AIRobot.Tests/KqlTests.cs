using System.Text.RegularExpressions;
using Kusto.Language;
using Kusto.Language.Symbols;

namespace AIRobot.Tests;

public sealed class KqlTests
{
    [Fact]
    public void AllQueriesBindAgainstTheDeclaredTableAndStoredFunctions()
    {
        var directory = Path.Join(AppContext.BaseDirectory, "kql");
        var schema = File.ReadAllText(Path.Join(directory, "schema.kql"));
        var commands = Regex.Split(schema.Trim(), @"\r?\n\r?\n");
        var functions = new List<string>();
        foreach (var command in commands)
        {
            Assert.Empty(KustoCode.Parse(command).GetSyntaxDiagnostics());
            var match = Regex.Match(command, @"\) (\w+)(\(fromUtc:datetime, untilUtc:datetime\) \{[\s\S]+\})");
            if (match.Success)
                functions.Add($"let {match.Groups[1]} = {match.Groups[2]};");
        }
        var table = new TableSymbol("RobotWindows", commands[0][commands[0].IndexOf('(')..]);
        var globals = GlobalState.Default.WithDatabase(new DatabaseSymbol("AIRobot", table));
        foreach (var file in Directory.GetFiles(directory, "*.kql").Where(p => Path.GetFileName(p) != "schema.kql"))
        {
            var code = KustoCode.ParseAndAnalyze(string.Join('\n', functions) + "\n" + File.ReadAllText(file), globals);
            var diagnostics = code.GetDiagnostics().Select(d => $"{file}: {d.Message}").ToArray();
            Assert.Empty(diagnostics);
        }
    }
}
