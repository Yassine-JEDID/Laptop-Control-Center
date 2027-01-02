using System.Management;
using System.Runtime.InteropServices;

namespace ControlCenter.App;

internal static class ScreenBrightnessService
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct PhysicalMonitor
    {
        public IntPtr hPhysicalMonitor;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        public string szPhysicalMonitorDescription;
    }

    private delegate bool MonitorEnumProc(IntPtr hMonitor, IntPtr hdcMonitor, IntPtr lprcMonitor, IntPtr dwData);

    [DllImport("user32.dll")]
    private static extern bool EnumDisplayMonitors(IntPtr hdc, IntPtr lprcClip, MonitorEnumProc lpfnEnum, IntPtr dwData);

    [DllImport("dxva2.dll", SetLastError = true)]
    private static extern bool GetNumberOfPhysicalMonitorsFromHMONITOR(IntPtr hMonitor, out uint pdwNumberOfPhysicalMonitors);

    [DllImport("dxva2.dll", SetLastError = true)]
    private static extern bool GetPhysicalMonitorsFromHMONITOR(IntPtr hMonitor, uint dwPhysicalMonitorArraySize, [Out] PhysicalMonitor[] pPhysicalMonitorArray);

    [DllImport("dxva2.dll", SetLastError = true)]
    private static extern bool DestroyPhysicalMonitors(uint dwPhysicalMonitorArraySize, [In] PhysicalMonitor[] pPhysicalMonitorArray);

    [DllImport("dxva2.dll", SetLastError = true)]
    private static extern bool GetMonitorBrightness(IntPtr hMonitor, out uint pdwMinimumBrightness, out uint pdwCurrentBrightness, out uint pdwMaximumBrightness);

    [DllImport("dxva2.dll", SetLastError = true)]
    private static extern bool SetMonitorBrightness(IntPtr hMonitor, uint dwNewBrightness);

    public static int? GetBrightness()
    {
        try
        {
            using var searcher = new ManagementObjectSearcher(@"root\WMI", "SELECT CurrentBrightness FROM WmiMonitorBrightness");
            foreach (ManagementObject obj in searcher.Get())
            {
                using (obj)
                {
                    if (obj["CurrentBrightness"] is byte level)
                        return Math.Clamp((int)level, 0, 100);
                    if (obj["CurrentBrightness"] is not null)
                        return Math.Clamp(Convert.ToInt32(obj["CurrentBrightness"]), 0, 100);
                }
            }
        }
        catch
        {
        }

        return GetExternalBrightness();
    }

    public static bool SetBrightness(int percent)
    {
        var clamped = (byte)Math.Clamp(percent, 0, 100);
        var updated = false;
        try
        {
            using var searcher = new ManagementObjectSearcher(@"root\WMI", "SELECT * FROM WmiMonitorBrightnessMethods");
            foreach (ManagementObject obj in searcher.Get())
            {
                using (obj)
                {
                    obj.InvokeMethod("WmiSetBrightness", new object[] { 1u, clamped });
                    updated = true;
                }
            }
        }
        catch
        {
        }

        if (SetExternalBrightness(clamped))
            updated = true;

        return updated;
    }

    private static int? GetExternalBrightness()
    {
        int? result = null;
        try
        {
            EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, (hMon, _, _, _) =>
            {
                if (!GetNumberOfPhysicalMonitorsFromHMONITOR(hMon, out var count) || count == 0)
                    return true;

                var monitors = new PhysicalMonitor[count];
                if (GetPhysicalMonitorsFromHMONITOR(hMon, count, monitors))
                {
                    try
                    {
                        foreach (var mon in monitors)
                        {
                            if (GetMonitorBrightness(mon.hPhysicalMonitor, out var min, out var cur, out var max) && max > min)
                            {
                                result = Math.Clamp((int)Math.Round((cur - min) * 100.0 / (max - min)), 0, 100);
                                break;
                            }
                        }
                    }
                    finally
                    {
                        DestroyPhysicalMonitors(count, monitors);
                    }
                }
                return !result.HasValue;
            }, IntPtr.Zero);
        }
        catch
        {
        }
        return result;
    }

    private static bool SetExternalBrightness(int percent)
    {
        var anySet = false;
        try
        {
            EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, (hMon, _, _, _) =>
            {
                if (!GetNumberOfPhysicalMonitorsFromHMONITOR(hMon, out var count) || count == 0)
                    return true;

                var monitors = new PhysicalMonitor[count];
                if (GetPhysicalMonitorsFromHMONITOR(hMon, count, monitors))
                {
                    try
                    {
                        foreach (var mon in monitors)
                        {
                            if (GetMonitorBrightness(mon.hPhysicalMonitor, out var min, out _, out var max) && max > min)
                            {
                                var raw = (uint)Math.Clamp((int)Math.Round(min + (max - min) * (percent / 100.0)), (int)min, (int)max);
                                if (SetMonitorBrightness(mon.hPhysicalMonitor, raw))
                                    anySet = true;
                            }
                        }
                    }
                    finally
                    {
                        DestroyPhysicalMonitors(count, monitors);
                    }
                }
                return true;
            }, IntPtr.Zero);
        }
        catch
        {
        }
        return anySet;
    }
}
