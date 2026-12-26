using System.Diagnostics;
using System.IO;
using System.Text.Json;
using Microsoft.VisualBasic.FileIO;

namespace ControlCenter.App;

internal enum StockItemKind
{
    HotkeyService,
    ClipboardService,
    StoreApps,
    Files
}

internal sealed record StockSoftwareItem(StockItemKind Kind, string Title, string Detail, bool Removable);

/// <summary>
/// Detects and safely removes stock Clevo Control Center services, Store apps,
/// and leftover files while leaving AcpiBridge.sys and keyboard/touchpad filter
/// drivers untouched.
/// </summary>
internal static class StockSoftwareService
{
    private const string HotkeyService = "CCDCHUService";
    private const string ClipboardService = "HKClipSvc";

    public static string StockFolder =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "ControlCenter");

    public static List<StockSoftwareItem> Detect()
    {
        var items = new List<StockSoftwareItem>();
        AddService(items, StockItemKind.HotkeyService, HotkeyService, "Control Center Hotkey Service");
        AddService(items, StockItemKind.ClipboardService, ClipboardService, "HotKey Clipboard Service");

        var apps = QueryStoreApps();
        if (apps.Installed.Count > 0 || apps.Provisioned.Count > 0)
        {
            var names = apps.Names.Count > 0 ? apps.Names : apps.Provisioned;
            items.Add(new StockSoftwareItem(
                StockItemKind.StoreApps,
                "Stock Store Apps",
                $"{names.Count} found ({string.Join(", ", names.Select(FriendlyName).Distinct())})",
                true));
        }

        if (Directory.Exists(StockFolder))
        {
            long bytes = 0;
            try
            {
                bytes = new DirectoryInfo(StockFolder)
                    .EnumerateFiles("*", System.IO.SearchOption.AllDirectories)
                    .Sum(f => f.Length);
            }
            catch
            {
            }

            items.Add(new StockSoftwareItem(
                StockItemKind.Files,
                "Leftover Files",
                $"{StockFolder} ({bytes / 1048576.0:0.#} MB)",
                true));
        }

        return items;
    }

    public static (int RemovedCount, List<string> Errors) RemoveAll()
    {
        var items = Detect().Where(i => i.Removable).ToList();
        var removed = 0;
        var errors = new List<string>();

        foreach (var item in items)
        {
            try
            {
                switch (item.Kind)
                {
                    case StockItemKind.HotkeyService:
                        DisableService(HotkeyService);
                        StopProcessesUnder(StockFolder);
                        removed++;
                        break;
                    case StockItemKind.ClipboardService:
                        DisableService(ClipboardService);
                        removed++;
                        break;
                    case StockItemKind.StoreApps:
                        RemoveStoreApps();
                        removed++;
                        break;
                    case StockItemKind.Files:
                        Run("sc.exe", $"stop {ClipboardService}");
                        StopProcessesUnder(StockFolder);
                        Thread.Sleep(500);
                        FileSystem.DeleteDirectory(
                            StockFolder,
                            UIOption.OnlyErrorDialogs,
                            RecycleOption.SendToRecycleBin);
                        removed++;
                        break;
                }
            }
            catch (Exception ex)
            {
                errors.Add($"{item.Title}: {ex.Message}");
            }
        }

        return (removed, errors);
    }

    private static void AddService(List<StockSoftwareItem> items, StockItemKind kind, string name, string title)
    {
        var (exists, running, disabled) = GetServiceState(name);
        if (!exists) return;
        var state = running ? "Running" : disabled ? "Disabled" : "Stopped";
        items.Add(new StockSoftwareItem(kind, title, $"{name} · {state}", running || !disabled));
    }

    private static void DisableService(string name)
    {
        Run("sc.exe", $"stop {name}");
        var (code, output) = Run("sc.exe", $"config {name} start= disabled");
        if (code != 0)
            throw new InvalidOperationException($"sc config failed ({code}): {output.Trim()}");
    }

    private sealed record StoreAppsResult(List<string> Installed, List<string> Names, List<string> Provisioned);

    private static StoreAppsResult QueryStoreApps()
    {
        const string script =
            "$a = @(Get-AppxPackage -AllUsers -Name 'CLEVOCO.*' -ErrorAction SilentlyContinue);" +
            "$p = @(Get-AppxProvisionedPackage -Online -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'CLEVOCO.*' });" +
            "ConvertTo-Json -Compress -InputObject @{ Installed = @($a | ForEach-Object PackageFullName); " +
            "Names = @($a | ForEach-Object Name | Select-Object -Unique); Provisioned = @($p | ForEach-Object PackageName) }";
        try
        {
            var (code, output) = RunPowerShell(script);
            if (code != 0 || string.IsNullOrWhiteSpace(output))
                return new StoreAppsResult([], [], []);
            using var doc = JsonDocument.Parse(output.Trim());
            return new StoreAppsResult(
                ReadStringList(doc.RootElement, "Installed"),
                ReadStringList(doc.RootElement, "Names"),
                ReadStringList(doc.RootElement, "Provisioned"));
        }
        catch
        {
            return new StoreAppsResult([], [], []);
        }
    }

    private static void RemoveStoreApps()
    {
        var apps = QueryStoreApps();
        foreach (var full in apps.Installed)
            RunPowerShell($"Remove-AppxPackage -Package '{full}' -AllUsers -ErrorAction SilentlyContinue");
        foreach (var name in apps.Provisioned)
            RunPowerShell($"Remove-AppxProvisionedPackage -Online -PackageName '{name}' -ErrorAction SilentlyContinue | Out-Null");
    }

    private static string FriendlyName(string package)
    {
        var name = package.Split('_')[0];
        if (name.StartsWith("CLEVOCO.", StringComparison.OrdinalIgnoreCase))
            name = name[8..];
        return name switch
        {
            "FnhotkeysandOSD" => "Fn Hotkeys & OSD",
            "ControlCenter3.0" or "CC30" => "Control Center 3.0",
            _ => name
        };
    }

    private static List<string> ReadStringList(JsonElement root, string key)
    {
        var list = new List<string>();
        if (!root.TryGetProperty(key, out var prop)) return list;
        if (prop.ValueKind == JsonValueKind.Array)
            list.AddRange(prop.EnumerateArray().Where(e => e.ValueKind == JsonValueKind.String).Select(e => e.GetString()!));
        else if (prop.ValueKind == JsonValueKind.String && prop.GetString() is string s)
            list.Add(s);
        return list;
    }

    private static (bool Exists, bool Running, bool Disabled) GetServiceState(string name)
    {
        var (code, query) = Run("sc.exe", $"query {name}");
        if (code == 1060 || query.Contains("1060", StringComparison.Ordinal))
            return (false, false, false);
        var (_, config) = Run("sc.exe", $"qc {name}");
        var running = query.Contains("RUNNING", StringComparison.OrdinalIgnoreCase) ||
                      query.Contains("START_PENDING", StringComparison.OrdinalIgnoreCase);
        var disabled = config.Contains("DISABLED", StringComparison.OrdinalIgnoreCase);
        return (true, running, disabled);
    }

    private static void StopProcessesUnder(string folder)
    {
        var prefix = folder.TrimEnd('\\') + "\\";
        foreach (var proc in Process.GetProcesses())
        {
            try
            {
                var path = proc.MainModule?.FileName;
                if (path is not null && path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    proc.Kill();
            }
            catch
            {
            }
            finally
            {
                proc.Dispose();
            }
        }
    }

    private static (int Code, string Output) RunPowerShell(string script) =>
        Run("powershell.exe", $"-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command \"{script.Replace("\"", "\\\"")}\"", 120_000);

    private static (int Code, string Output) Run(string file, string args, int timeoutMs = 15_000)
    {
        using var process = Process.Start(new ProcessStartInfo(file, args)
        {
            CreateNoWindow = true,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        })!;
        var stdout = process.StandardOutput.ReadToEndAsync();
        var stderr = process.StandardError.ReadToEndAsync();
        if (!process.WaitForExit(timeoutMs))
        {
            try { process.Kill(); } catch { }
            return (-1, "timed out");
        }
        return (process.ExitCode, stdout.Result + stderr.Result);
    }
}
