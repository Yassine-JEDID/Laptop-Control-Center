using System.Diagnostics;
using System.IO;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace ControlCenter.App;

/// <summary>
/// Applies or removes AdGuard DNS (IPv4/IPv6 + Windows 11 DoH) on physical
/// Ethernet and Wi-Fi adapters while leaving VPN and virtual adapters alone.
/// </summary>
internal static class AdGuardDnsService
{
    private static readonly string[] V4 = ["94.140.14.14", "94.140.15.15"];
    private static readonly string[] V6 = ["2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"];
    private const string DohTemplate = "https://dns.adguard-dns.com/dns-query";
    private const string InterfaceParamsKey = @"SYSTEM\CurrentControlSet\Services\Dnscache\InterfaceSpecificParameters";
    private static readonly Regex VirtualAdapterPattern = new(
        "Virtual|Hyper-V|VPN|TAP-|Tunnel|Loopback|VMware|VirtualBox|WAN Miniport|Wi-Fi Direct|Npcap|WireGuard|Tailscale|ZeroTier|Cisco AnyConnect|Fortinet",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly object Sync = new();
    private static bool _templatesAdded;

    private static List<NetworkInterface> GetPhysicalAdapters() =>
        NetworkInterface.GetAllNetworkInterfaces()
            .Where(n => n.NetworkInterfaceType is NetworkInterfaceType.Ethernet
                or NetworkInterfaceType.Wireless80211
                or NetworkInterfaceType.GigabitEthernet
                or NetworkInterfaceType.FastEthernetT
                or NetworkInterfaceType.FastEthernetFx)
            .Where(n => !VirtualAdapterPattern.IsMatch(n.Description) && !VirtualAdapterPattern.IsMatch(n.Name))
            .ToList();

    public static bool IsEnabled()
    {
        try
        {
            return GetPhysicalAdapters().Any(UsesAdGuard);
        }
        catch
        {
            return false;
        }
    }

    public static int Enable()
    {
        lock (Sync)
        {
            AddDohTemplates();
            var changed = 0;
            foreach (var adapter in GetPhysicalAdapters())
            {
                SetAdapterDoh(adapter.Id, enabled: true);
                var (v4, v6) = GetInterfaceIndexes(adapter);
                if (v4 > 0)
                {
                    RunNetsh($"interface ipv4 set dnsservers name={v4} source=static address={V4[0]} register=primary validate=no");
                    RunNetsh($"interface ipv4 add dnsservers name={v4} address={V4[1]} index=2 validate=no");
                }
                if (v6 > 0)
                {
                    RunNetsh($"interface ipv6 set dnsservers name={v6} source=static address={V6[0]} register=primary validate=no");
                    RunNetsh($"interface ipv6 add dnsservers name={v6} address={V6[1]} index=2 validate=no");
                }
                changed++;
            }
            if (changed > 0)
                Run("ipconfig.exe", "/flushdns");
            return changed;
        }
    }

    public static void Disable()
    {
        lock (Sync)
        {
            foreach (var adapter in GetPhysicalAdapters())
            {
                SetAdapterDoh(adapter.Id, enabled: false);
                if (!UsesAdGuard(adapter))
                    continue;

                var (v4, v6) = GetInterfaceIndexes(adapter);
                if (v4 > 0) RunNetsh($"interface ipv4 set dnsservers name={v4} source=dhcp");
                if (v6 > 0) RunNetsh($"interface ipv6 set dnsservers name={v6} source=dhcp");
            }
            Run("ipconfig.exe", "/flushdns");
        }
    }

    private static bool UsesAdGuard(NetworkInterface adapter)
    {
        try
        {
            foreach (var dns in adapter.GetIPProperties().DnsAddresses)
            {
                var ip = dns.ToString();
                if (ip == V4[0] || ip == V4[1] || ip == V6[0] || ip == V6[1])
                    return true;
            }
        }
        catch
        {
        }
        return false;
    }

    private static (int V4Index, int V6Index) GetInterfaceIndexes(NetworkInterface adapter)
    {
        try
        {
            var props = adapter.GetIPProperties();
            var v4 = adapter.Supports(NetworkInterfaceComponent.IPv4) ? props.GetIPv4Properties().Index : -1;
            var v6 = adapter.Supports(NetworkInterfaceComponent.IPv6) ? props.GetIPv6Properties().Index : -1;
            return (v4, v6);
        }
        catch
        {
            return (-1, -1);
        }
    }

    private static void AddDohTemplates()
    {
        if (_templatesAdded) return;
        _templatesAdded = true;
        foreach (var address in V4.Concat(V6))
        {
            var isV6 = address.Contains(':');
            var auto = isV6 ? "no" : "yes";
            RunNetsh($"dns add encryption server={address} dohtemplate={DohTemplate} autoupgrade={auto} udpfallback=no");
        }
    }

    private static void SetAdapterDoh(string adapterId, bool enabled)
    {
        try
        {
            var subKeyPath = $@"{InterfaceParamsKey}\{adapterId}\DohInterfaceSettings\Doh";
            if (enabled)
            {
                using var key = Registry.LocalMachine.CreateSubKey(subKeyPath, writable: true);
                key?.SetValue("DohFlags", 1L, RegistryValueKind.QWord);
            }
            else
            {
                Registry.LocalMachine.DeleteSubKeyTree($@"{InterfaceParamsKey}\{adapterId}\DohInterfaceSettings", throwOnMissingSubKey: false);
            }
        }
        catch
        {
        }
    }

    private static void RunNetsh(string args) => Run("netsh.exe", args);

    private static (int ExitCode, string Output) Run(string exe, string args)
    {
        try
        {
            var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, exe), args)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            using var process = Process.Start(psi);
            if (process is null) return (-1, "Failed to start process");
            var output = process.StandardOutput.ReadToEnd() + process.StandardError.ReadToEnd();
            if (!process.WaitForExit(15_000))
            {
                try { process.Kill(); } catch { }
                return (-1, "Timed out");
            }
            return (process.ExitCode, output.Trim());
        }
        catch (Exception ex)
        {
            return (-1, ex.Message);
        }
    }
}
