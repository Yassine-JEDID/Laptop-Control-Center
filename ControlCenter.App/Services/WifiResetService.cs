using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Management;
using System.Text;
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
            if (TryResetViaService(pnpId))
                return (true, $"Reset {name}");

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

            if (IsAccessDenied(restartCode, restartOut) || IsAccessDenied(disableCode, restartOut))
            {
                var (elevCode, elevOut) = RunPnputilElevated($"/restart-device \"{pnpId}\"");
                if (elevCode == 0)
                    return (true, $"Reset {name}");
                return (false, string.IsNullOrWhiteSpace(elevOut) ? "Wi-Fi reset failed" : elevOut);
            }

            return (false, string.IsNullOrWhiteSpace(restartOut) ? "Wi-Fi reset failed (run as Admin)" : restartOut);
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    private static bool TryResetViaService(string pnpId)
    {
        try
        {
            using var pipe = new NamedPipeClientStream(".", "ControlCenter_Svc", PipeDirection.InOut);
            pipe.Connect(500);
            var payload = Encoding.UTF8.GetBytes($"RESET_WIFI:{pnpId}\n");
            pipe.Write(payload, 0, payload.Length);
            pipe.Flush();
            var buf = new byte[64];
            var read = pipe.Read(buf, 0, buf.Length);
            var reply = Encoding.UTF8.GetString(buf, 0, read);
            return reply.StartsWith("OK", StringComparison.OrdinalIgnoreCase);
        }
        catch
        {
            return false;
        }
    }

    private static bool IsAccessDenied(int exitCode, string output) =>
        exitCode == 5 ||
        output.Contains("Access is denied", StringComparison.OrdinalIgnoreCase) ||
        output.Contains("administrator", StringComparison.OrdinalIgnoreCase);

    private static (string Name, string PnpId)? FindWifiDevice()
    {
        (string Name, string PnpId)? fallback = null;
        using var searcher = new ManagementObjectSearcher(
            "SELECT Name, PNPDeviceID, Status FROM Win32_PnPEntity WHERE PNPClass = 'Net' AND Present = TRUE");
        foreach (ManagementObject obj in searcher.Get())
        {
            using (obj)
            {
                var name = obj["Name"] as string ?? "";
                var pnpId = obj["PNPDeviceID"] as string ?? "";
                if (string.IsNullOrWhiteSpace(pnpId)) continue;
                if (!WifiNamePattern.IsMatch(name)) continue;
                if (name.Contains("Virtual", StringComparison.OrdinalIgnoreCase)) continue;
                if (pnpId.StartsWith("PCI\\", StringComparison.OrdinalIgnoreCase) ||
                    pnpId.StartsWith("USB\\", StringComparison.OrdinalIgnoreCase))
                    return (name, pnpId);
                fallback ??= (name, pnpId);
            }
        }
        return fallback;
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

    private static (int ExitCode, string Output) RunPnputilElevated(string args)
    {
        try
        {
            var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "pnputil.exe"), args)
            {
                UseShellExecute = true,
                Verb = "runas",
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using var process = Process.Start(psi);
            if (process is null) return (-1, "Could not launch elevated pnputil.exe");
            if (!process.WaitForExit(20_000))
            {
                try { process.Kill(); } catch { }
                return (-1, "pnputil timed out");
            }
            return (process.ExitCode, process.ExitCode == 0 ? "OK" : $"pnputil exited with code {process.ExitCode}");
        }
        catch (System.ComponentModel.Win32Exception ex)
        {
            return (ex.NativeErrorCode, ex.Message);
        }
    }
}
