using Microsoft.Win32;
using System.Runtime.InteropServices;
using System.Security;
using System.Text;

namespace ControlCenter.App;

internal sealed record MemoryTelemetry(double UsagePercent, ulong UsedBytes, ulong TotalBytes);
internal sealed record GpuTelemetry(string? Name, uint? FrequencyMHz, double? UsagePercent, double? PowerWatts, int? TemperatureC, MemoryTelemetry? Memory);
internal sealed record BatteryTelemetry(int? Percent, bool? OnAc, bool IsCharging, bool HasBattery);

internal static class SystemTelemetry
{
    private static readonly object CpuLock = new();
    private static ulong _previousCpuTotal;
    private static ulong _previousCpuIdle;
    private static readonly object NvmlLock = new();
    private static bool _nvmlAttempted;
    private static IntPtr _nvmlLibrary;
    private static IntPtr _gpuHandle;
    private static NvmlUtilizationDelegate? _getUtilization;
    private static NvmlPowerDelegate? _getPower;
    private static NvmlTemperatureDelegate? _getTemperature;
    private static NvmlMemoryDelegate? _getMemory;
    private static NvmlNameDelegate? _getName;
    private static NvmlClockDelegate? _getClock;

    private const int ProcessorInformation = 11;
    private const uint GraphicsClock = 0;

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeFileTime
    {
        public uint Low;
        public uint High;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    private struct MemoryStatusEx
    {
        public uint Length;
        public uint MemoryLoad;
        public ulong TotalPhysical;
        public ulong AvailablePhysical;
        public ulong TotalPageFile;
        public ulong AvailablePageFile;
        public ulong TotalVirtual;
        public ulong AvailableVirtual;
        public ulong AvailableExtendedVirtual;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct SystemPowerStatus
    {
        public byte AcLineStatus;
        public byte BatteryFlag;
        public byte BatteryLifePercent;
        public byte SystemStatusFlag;
        public uint BatteryLifeTime;
        public uint BatteryFullLifeTime;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NvmlUtilization
    {
        public uint Gpu;
        public uint Memory;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NvmlMemoryInfo
    {
        public ulong Total;
        public ulong Free;
        public ulong Used;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessorPowerInformation
    {
        public uint Number;
        public uint MaxMhz;
        public uint CurrentMhz;
        public uint MhzLimit;
        public uint MaxIdleState;
        public uint CurrentIdleState;
    }

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlInitDelegate();

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlGetHandleDelegate(uint index, out IntPtr device);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlUtilizationDelegate(IntPtr device, out NvmlUtilization utilization);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlPowerDelegate(IntPtr device, out uint milliwatts);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlTemperatureDelegate(IntPtr device, uint sensor, out uint temperature);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlMemoryDelegate(IntPtr device, out NvmlMemoryInfo memory);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlNameDelegate(IntPtr device, [MarshalAs(UnmanagedType.LPStr)] StringBuilder name, uint length);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int NvmlClockDelegate(IntPtr device, uint clockType, out uint clockMHz);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetSystemTimes(out NativeFileTime idleTime, out NativeFileTime kernelTime, out NativeFileTime userTime);

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Auto)]
    private static extern bool GlobalMemoryStatusEx(ref MemoryStatusEx buffer);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetSystemPowerStatus(out SystemPowerStatus status);

    [DllImport("powrprof.dll")]
    private static extern int CallNtPowerInformation(
        int informationLevel,
        IntPtr inputBuffer,
        uint inputBufferLength,
        [Out] ProcessorPowerInformation[] outputBuffer,
        uint outputBufferLength);

    public static string ReadCpuName()
    {
        try
        {
            var name = Registry.GetValue(
                @"HKEY_LOCAL_MACHINE\HARDWARE\DESCRIPTION\System\CentralProcessor\0",
                "ProcessorNameString",
                null) as string;
            if (!string.IsNullOrWhiteSpace(name))
                return name.Trim();
        }
        catch (UnauthorizedAccessException)
        {
        }
        catch (SecurityException)
        {
        }

        return Environment.GetEnvironmentVariable("PROCESSOR_IDENTIFIER") ?? "CPU";
    }

    public static uint? ReadCpuFrequencyMHz()
    {
        var processors = new ProcessorPowerInformation[Environment.ProcessorCount];
        var bufferSize = (uint)(Marshal.SizeOf<ProcessorPowerInformation>() * processors.Length);
        if (CallNtPowerInformation(ProcessorInformation, IntPtr.Zero, 0, processors, bufferSize) != 0)
            return null;

        ulong totalMHz = 0;
        uint measuredProcessors = 0;
        foreach (var processor in processors)
        {
            if (processor.CurrentMhz == 0)
                continue;
            totalMHz += processor.CurrentMhz;
            measuredProcessors++;
        }

        return measuredProcessors == 0 ? null : (uint)Math.Round((double)totalMHz / measuredProcessors);
    }

    public static double? ReadCpuUsagePercent()
    {
        if (!GetSystemTimes(out var idleTime, out var kernelTime, out var userTime))
            return null;

        var idle = ToUInt64(idleTime);
        var total = ToUInt64(kernelTime) + ToUInt64(userTime);
        lock (CpuLock)
        {
            if (_previousCpuTotal == 0 || total <= _previousCpuTotal)
            {
                _previousCpuTotal = total;
                _previousCpuIdle = idle;
                return null;
            }

            var totalDelta = total - _previousCpuTotal;
            var idleDelta = idle >= _previousCpuIdle ? idle - _previousCpuIdle : 0;
            _previousCpuTotal = total;
            _previousCpuIdle = idle;
            return Math.Clamp((totalDelta - Math.Min(idleDelta, totalDelta)) * 100.0 / totalDelta, 0, 100);
        }
    }

    public static MemoryTelemetry? ReadMemoryUsage()
    {
        var status = new MemoryStatusEx { Length = (uint)Marshal.SizeOf<MemoryStatusEx>() };
        if (!GlobalMemoryStatusEx(ref status) || status.TotalPhysical == 0)
            return null;

        var used = status.TotalPhysical - status.AvailablePhysical;
        return new MemoryTelemetry(used * 100.0 / status.TotalPhysical, used, status.TotalPhysical);
    }

    public static GpuTelemetry? ReadGpu()
    {
        EnsureNvml();
        if (_gpuHandle == IntPtr.Zero)
            return null;

        double? usage = null;
        double? power = null;
        int? temperature = null;
        MemoryTelemetry? memory = null;
        string? name = null;
        uint? frequencyMHz = null;

        if (_getName is not null)
        {
            var buffer = new StringBuilder(128);
            if (_getName(_gpuHandle, buffer, (uint)buffer.Capacity) == 0)
                name = buffer.ToString();
        }
        if (_getClock is not null && _getClock(_gpuHandle, GraphicsClock, out var clockMHz) == 0)
            frequencyMHz = clockMHz;
        if (_getUtilization is not null && _getUtilization(_gpuHandle, out var utilization) == 0)
            usage = Math.Clamp(utilization.Gpu, 0, 100);
        if (_getPower is not null && _getPower(_gpuHandle, out var milliwatts) == 0)
            power = milliwatts / 1000.0;
        if (_getTemperature is not null && _getTemperature(_gpuHandle, 0, out var degrees) == 0 && degrees <= 110)
            temperature = (int)degrees;
        if (_getMemory is not null && _getMemory(_gpuHandle, out var gpuMemory) == 0 && gpuMemory.Total > 0)
            memory = new MemoryTelemetry(gpuMemory.Used * 100.0 / gpuMemory.Total, gpuMemory.Used, gpuMemory.Total);

        return new GpuTelemetry(name, frequencyMHz, usage, power, temperature, memory);
    }

    public static BatteryTelemetry? ReadBattery()
    {
        if (!GetSystemPowerStatus(out var status))
            return null;

        return new BatteryTelemetry(
            status.BatteryLifePercent == byte.MaxValue ? null : status.BatteryLifePercent,
            status.AcLineStatus switch { 0 => false, 1 => true, _ => null },
            (status.BatteryFlag & 8) != 0,
            (status.BatteryFlag & 128) == 0);
    }

    private static ulong ToUInt64(NativeFileTime time) => ((ulong)time.High << 32) | time.Low;

    private static void EnsureNvml()
    {
        lock (NvmlLock)
        {
            if (_nvmlAttempted)
                return;
            _nvmlAttempted = true;

            if (!NativeLibrary.TryLoad("nvml.dll", out _nvmlLibrary) &&
                !NativeLibrary.TryLoad("nvidia-ml.dll", out _nvmlLibrary))
                return;

            var initialize = GetExport<NvmlInitDelegate>(_nvmlLibrary, "nvmlInit_v2")
                ?? GetExport<NvmlInitDelegate>(_nvmlLibrary, "nvmlInit");
            var getHandle = GetExport<NvmlGetHandleDelegate>(_nvmlLibrary, "nvmlDeviceGetHandleByIndex_v2")
                ?? GetExport<NvmlGetHandleDelegate>(_nvmlLibrary, "nvmlDeviceGetHandleByIndex");
            if (initialize is null || getHandle is null || initialize() != 0 ||
                getHandle(0, out _gpuHandle) != 0)
            {
                _gpuHandle = IntPtr.Zero;
                return;
            }

            _getUtilization = GetExport<NvmlUtilizationDelegate>(_nvmlLibrary, "nvmlDeviceGetUtilizationRates");
            _getPower = GetExport<NvmlPowerDelegate>(_nvmlLibrary, "nvmlDeviceGetPowerUsage");
            _getTemperature = GetExport<NvmlTemperatureDelegate>(_nvmlLibrary, "nvmlDeviceGetTemperature");
            _getMemory = GetExport<NvmlMemoryDelegate>(_nvmlLibrary, "nvmlDeviceGetMemoryInfo");
            _getName = GetExport<NvmlNameDelegate>(_nvmlLibrary, "nvmlDeviceGetName");
            _getClock = GetExport<NvmlClockDelegate>(_nvmlLibrary, "nvmlDeviceGetClockInfo");
        }
    }

    private static T? GetExport<T>(IntPtr library, string name) where T : Delegate
    {
        return NativeLibrary.TryGetExport(library, name, out var address)
            ? Marshal.GetDelegateForFunctionPointer<T>(address)
            : null;
    }
}
