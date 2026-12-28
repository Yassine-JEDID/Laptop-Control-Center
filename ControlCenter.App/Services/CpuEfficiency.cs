using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace ControlCenter.App;

internal static class CpuEfficiency
{
    private const int ProcessPowerThrottling = 4;
    private const uint ProcessPowerThrottlingCurrentVersion = 1;
    private const uint ProcessPowerThrottlingExecutionSpeed = 0x1;
    private const int CpuSetInformationType = 0;

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessPowerThrottlingState
    {
        public uint Version;
        public uint ControlMask;
        public uint StateMask;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetProcessInformation(
        IntPtr hProcess,
        int processInformationClass,
        ref ProcessPowerThrottlingState processInformation,
        int processInformationSize);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetSystemCpuSetInformation(
        IntPtr information,
        uint bufferLength,
        out uint returnedLength,
        IntPtr process,
        uint flags);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetProcessDefaultCpuSets(
        IntPtr process,
        uint[] cpuSetIds,
        uint cpuSetIdCount);

    private const string UserGpuPreferencesPath = @"Software\Microsoft\DirectX\UserGpuPreferences";
    private const string PowerSavingGpuPreference = "GpuPreference=1;";

    public static void ApplyToCurrentProcess()
    {
        PreferIntegratedGpu();
        var processHandle = Process.GetCurrentProcess().Handle;
        EnableEcoQoS(processHandle);
        TryAssignToEfficiencyCores(processHandle);
    }

    private static void PreferIntegratedGpu()
    {
        try
        {
            var exePath = Environment.ProcessPath;
            if (string.IsNullOrWhiteSpace(exePath))
                return;

            using var key = Registry.CurrentUser.CreateSubKey(UserGpuPreferencesPath, writable: true);
            if (key is null)
                return;

            var current = key.GetValue(exePath) as string;
            if (!string.Equals(current, PowerSavingGpuPreference, StringComparison.OrdinalIgnoreCase))
                key.SetValue(exePath, PowerSavingGpuPreference, RegistryValueKind.String);
        }
        catch
        {
        }
    }

    private static void EnableEcoQoS(IntPtr processHandle)
    {
        try
        {
            var state = new ProcessPowerThrottlingState
            {
                Version = ProcessPowerThrottlingCurrentVersion,
                ControlMask = ProcessPowerThrottlingExecutionSpeed,
                StateMask = ProcessPowerThrottlingExecutionSpeed,
            };
            SetProcessInformation(
                processHandle,
                ProcessPowerThrottling,
                ref state,
                Marshal.SizeOf<ProcessPowerThrottlingState>());
        }
        catch
        {
        }
    }

    private static void TryAssignToEfficiencyCores(IntPtr processHandle)
    {
        try
        {
            GetSystemCpuSetInformation(IntPtr.Zero, 0, out var requiredLength, processHandle, 0);
            if (requiredLength == 0)
                return;

            var buffer = Marshal.AllocHGlobal((int)requiredLength);
            try
            {
                if (!GetSystemCpuSetInformation(buffer, requiredLength, out var returnedLength, processHandle, 0) ||
                    returnedLength == 0)
                    return;

                var cpuSets = new List<(uint Id, byte EfficiencyClass)>();
                var offset = 0;
                while (offset + 20 <= returnedLength)
                {
                    var size = Marshal.ReadInt32(buffer, offset);
                    if (size <= 0 || offset + size > returnedLength)
                        break;

                    var type = Marshal.ReadInt32(buffer, offset + 4);
                    if (type == CpuSetInformationType)
                    {
                        var id = unchecked((uint)Marshal.ReadInt32(buffer, offset + 8));
                        var efficiencyClass = Marshal.ReadByte(buffer, offset + 18);
                        cpuSets.Add((id, efficiencyClass));
                    }

                    offset += size;
                }

                if (cpuSets.Count == 0)
                    return;

                var minEfficiency = cpuSets[0].EfficiencyClass;
                var maxEfficiency = cpuSets[0].EfficiencyClass;
                foreach (var (_, efficiencyClass) in cpuSets)
                {
                    if (efficiencyClass < minEfficiency)
                        minEfficiency = efficiencyClass;
                    if (efficiencyClass > maxEfficiency)
                        maxEfficiency = efficiencyClass;
                }

                // Only pin when the CPU is actually hybrid (has both E-cores and P-cores).
                if (minEfficiency == maxEfficiency)
                    return;

                var eCoreIds = cpuSets
                    .Where(c => c.EfficiencyClass == minEfficiency)
                    .Select(c => c.Id)
                    .ToArray();

                if (eCoreIds.Length > 0)
                    SetProcessDefaultCpuSets(processHandle, eCoreIds, (uint)eCoreIds.Length);
            }
            finally
            {
                Marshal.FreeHGlobal(buffer);
            }
        }
        catch
        {
        }
    }
}
