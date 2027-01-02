using System.Management;

namespace ControlCenter.App;

internal static class ScreenBrightnessService
{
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
        return null;
    }

    public static bool SetBrightness(int percent)
    {
        var clamped = (byte)Math.Clamp(percent, 0, 100);
        try
        {
            using var searcher = new ManagementObjectSearcher(@"root\WMI", "SELECT * FROM WmiMonitorBrightnessMethods");
            foreach (ManagementObject obj in searcher.Get())
            {
                using (obj)
                {
                    obj.InvokeMethod("WmiSetBrightness", new object[] { 1u, clamped });
                    return true;
                }
            }
        }
        catch
        {
        }
        return false;
    }
}
