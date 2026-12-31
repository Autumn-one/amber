using System.IO;
using System.Windows;

namespace Amber.ReleaseManager;

public partial class App : Application
{
    private static readonly string[] AutomationModeFlags =
    [
        "--self-test",
        "--remote-smoke-test",
        "--feed-smoke-test",
        "--push-test-message",
        "--clear-message",
        "--publish-telemetry-config",
        "--release-preflight",
        "--publish-current",
        "--delete-current-release",
    ];

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        var automationMode = SelectAutomationMode(e.Args, out var automationError);
        if (automationMode is not null || automationError.Length > 0)
        {
            ShutdownMode = ShutdownMode.OnExplicitShutdown;
            var output = ArgumentValue(e.Args, "--output")
                ?? Path.Combine(Path.GetTempPath(), "amber-release-manager-test.json");
            AutomationResult result;
            if (automationError.Length > 0)
            {
                result = new AutomationResult
                {
                    Success = false,
                    Mode = "argument-error",
                    Error = automationError,
                };
            }
            else
            {
                result = automationMode switch
                {
                    "--delete-current-release" => await AutomationRunner.RunDeleteCurrentReleaseAsync(),
                    "--release-preflight" => await AutomationRunner.RunReleasePreflightAsync(),
                    "--publish-current" => await AutomationRunner.RunPublishCurrentAsync(),
                    "--publish-telemetry-config" =>
                        await AutomationRunner.RunPublishTelemetryConfigurationAsync(),
                    "--push-test-message" => await AutomationRunner.RunPushTestMessageAsync(),
                    "--clear-message" => await AutomationRunner.RunClearMessageAsync(),
                    "--feed-smoke-test" => await AutomationRunner.RunFeedSmokeTestAsync(),
                    "--remote-smoke-test" => await AutomationRunner.RunRemoteSmokeTestAsync(),
                    _ => await AutomationRunner.RunLocalSelfTestAsync(),
                };
            }
            await AutomationRunner.WriteResultAsync(output, result);
            Shutdown(result.Success ? 0 : 1);
            return;
        }
        new MainWindow().Show();
    }

    internal static string? SelectAutomationMode(string[] arguments, out string error)
    {
        var selected = AutomationModeFlags
            .Where(flag => arguments.Contains(flag, StringComparer.OrdinalIgnoreCase))
            .ToArray();
        if (selected.Length > 1)
        {
            error = $"自动化模式参数互斥，只能指定一个: {string.Join(", ", selected)}";
            return null;
        }
        error = "";
        return selected.SingleOrDefault();
    }

    private static string? ArgumentValue(string[] arguments, string name)
    {
        for (var index = 0; index < arguments.Length - 1; index++)
        {
            if (arguments[index].Equals(name, StringComparison.OrdinalIgnoreCase))
                return arguments[index + 1];
        }
        return null;
    }
}
