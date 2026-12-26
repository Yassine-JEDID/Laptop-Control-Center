using System.Diagnostics;
using System.IO;
using System.Management;
using System.Text.RegularExpressions;

namespace ControlCenter.App;

/// <summary>
/// Restarts the system's Wi-Fi adapter via pnputil (requires Administrator).
/// </summary>
internal static class WifiResetService
{
    private static readonly Regex WifiNamePattern = new("Wi-?Fi|Wireless", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    public static (bool Ok, string Message) ResetWifiAdapter()
    {
        try
        {
            var device = FindWifiDevice();
            if (device is null)
                return (false, "No Wi-Fi adapter found");

            var (name, pnpId) = device.Value;
            var (restartCode, restartOut) = RunPnputil($"/restart-device \"{pnpId}\"");
            if (restartCode == 0)
                return (true, $"Reset {name}");

            var (disableCode, _) = RunPnputil($"/disable-device \"{pnpId}\"");
            if (disableCode == 0)
            {
                Thread.Sleep(500);
                var (enableCode, enableOut) = RunPnputil($"/enable-device \"{pnpId}\"");
                if (enableCode == 0)
                    return (true, $"Reset {name}");
                return (false, string.IsNullOrWhiteSpace(enableOut) ? "Wi-Fi enable failed" : enableOut);
            }

            return (false, string.IsNullOrWhiteSpace(restartOut) ? "Wi-Fi reset failed (run as Admin)" : restartOut);
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    private static (string Name, string PnpId)? FindWifiDevice()
    {
        using var searcher = new ManagementObjectSearcher(
            "SELECT Name, PNPDeviceID FROM Win32_PnPEntity WHERE PNPClass = 'Net'");
        foreach (ManagementObject obj in searcher.Get())
        {
            using (obj)
            {
                var name = obj["Name"] as string ?? "";
                var pnpId = obj["PNPDeviceID"] as string ?? "";
                if (string.IsNullOrWhiteSpace(pnpId)) continue;
                if (!WifiNamePattern.IsMatch(name)) continue;
                if (name.Contains("Virtual", StringComparison.OrdinalIgnoreCase)) continue;
                return (name, pnpId);
            }
        }
        return null;
    }

    private static (int ExitCode, string Output) RunPnputil(string args)
    {
        var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "pnputil.exe"), args)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        using var process = Process.Start(psi);
        if (process is null) return (-1, "Could not launch pnputil.exe");
        var output = process.StandardOutput.ReadToEnd() + process.StandardError.ReadToEnd();
        if (!process.WaitForExit(20_000))
        {
            try { process.Kill(); } catch { }
            return (-1, "pnputil timed out");
        }
        return (process.ExitCode, Regex.Replace(output.Trim(), @"\s+", " "));
    }
}
