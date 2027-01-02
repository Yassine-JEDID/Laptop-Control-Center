using LibreHardwareMonitor.Hardware;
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
    private static readonly object CpuPowerLock = new();
    private static readonly ProcessorPowerInformation[] ProcessorBuffer = new ProcessorPowerInformation[Environment.ProcessorCount];
    private static readonly uint ProcessorBufferSize = (uint)(Marshal.SizeOf<ProcessorPowerInformation>() * ProcessorBuffer.Length);
    private static readonly string CachedCpuName = ReadCpuNameUncached();
    private static ulong _previousCpuTotal;
    private static ulong _previousCpuIdle;
    private static readonly object LhmLock = new();
    private static bool _lhmAttempted;
    private static Computer? _lhmComputer;
    private static IHardware? _lhmCpu;
    private static ISensor? _lhmCpuPackagePower;
    private static readonly object PdhLock = new();
    private static bool _pdhAttempted;
    private static IntPtr _pdhQuery;
    private static IntPtr _pdhCpuPowerCounter;
    private static bool _pdhPrimed;
    private static readonly object NvmlLock = new();
    private static bool _nvmlAttempted;
    private static IntPtr _nvmlLibrary;
    private static IntPtr _gpuHandle;
    private static string? _gpuName;
    private static NvmlUtilizationDelegate? _getUtilization;
    private static NvmlPowerDelegate? _getPower;
    private static NvmlTemperatureDelegate? _getTemperature;
    private static NvmlMemoryDelegate? _getMemory;
    private static NvmlClockDelegate? _getClock;

    private const int ProcessorInformation = 11;
    private const uint GraphicsClock = 0;
    private const uint PdhFmtDouble = 0x00000200;

    [StructLayout(LayoutKind.Sequential)]
    private struct PdhFmtCounterValue
    {
        public uint CStatus;
        public double DoubleValue;
    }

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

    [DllImport("pdh.dll", CharSet = CharSet.Unicode)]
    private static extern int PdhOpenQueryW(string? szDataSource, IntPtr dwUserData, out IntPtr phQuery);

    [DllImport("pdh.dll", CharSet = CharSet.Unicode)]
    private static extern int PdhAddEnglishCounterW(IntPtr hQuery, string szFullCounterPath, IntPtr dwUserData, out IntPtr phCounter);

    [DllImport("pdh.dll")]
    private static extern int PdhCollectQueryData(IntPtr hQuery);

    [DllImport("pdh.dll")]
    private static extern int PdhGetFormattedCounterValue(IntPtr hCounter, uint dwFormat, out uint lpdwType, out PdhFmtCounterValue pValue);

    [DllImport("pdh.dll")]
    private static extern int PdhCloseQuery(IntPtr hQuery);

    public static string ReadCpuName() => CachedCpuName;

    public static double? ReadCpuPowerWatts()
    {
        var pdhWatts = ReadCpuPowerFromPdh();
        if (pdhWatts is not null)
            return pdhWatts;

        lock (LhmLock)
        {
            if (!_lhmAttempted)
            {
                _lhmAttempted = true;
                try
                {
                    _lhmComputer = new Computer { IsCpuEnabled = true };
                    _lhmComputer.Open();
                    _lhmCpu = _lhmComputer.Hardware.FirstOrDefault(h => h.HardwareType == HardwareType.Cpu);
                    if (_lhmCpu is not null)
                    {
                        _lhmCpu.Update();
                        _lhmCpuPackagePower =
                            _lhmCpu.Sensors.FirstOrDefault(s =>
                                s.SensorType == SensorType.Power &&
                                s.Name.Contains("Package", StringComparison.OrdinalIgnoreCase)) ??
                            _lhmCpu.Sensors.FirstOrDefault(s => s.SensorType == SensorType.Power);
                    }
                }
                catch
                {
                    _lhmCpuPackagePower = null;
                }
            }

            if (_lhmCpu is null || _lhmCpuPackagePower is null)
                return null;

            try
            {
                _lhmCpu.Update();
                return _lhmCpuPackagePower.Value is float watts && watts >= 0
                    ? Math.Round(watts, 1)
                    : null;
            }
            catch
            {
                return null;
            }
        }
    }

    private static double? ReadCpuPowerFromPdh()
    {
        lock (PdhLock)
        {
            if (!_pdhAttempted)
            {
                _pdhAttempted = true;
                try
                {
                    if (PdhOpenQueryW(null, IntPtr.Zero, out _pdhQuery) == 0 && _pdhQuery != IntPtr.Zero)
                    {
                        if (PdhAddEnglishCounterW(_pdhQuery, @"\Energy Meter(RAPL_Package0_PKG)\Power", IntPtr.Zero, out _pdhCpuPowerCounter) == 0 &&
                            _pdhCpuPowerCounter != IntPtr.Zero)
                        {
                            _pdhPrimed = PdhCollectQueryData(_pdhQuery) == 0;
                        }
                        else
                        {
                            PdhCloseQuery(_pdhQuery);
                            _pdhQuery = IntPtr.Zero;
                            _pdhCpuPowerCounter = IntPtr.Zero;
                        }
                    }
                }
                catch
                {
                    _pdhQuery = IntPtr.Zero;
                    _pdhCpuPowerCounter = IntPtr.Zero;
                }
            }

            if (_pdhQuery == IntPtr.Zero || _pdhCpuPowerCounter == IntPtr.Zero)
                return null;

            try
            {
                if (PdhCollectQueryData(_pdhQuery) != 0)
                    return null;
                if (!_pdhPrimed)
                {
                    _pdhPrimed = true;
                    return null;
                }
                if (PdhGetFormattedCounterValue(_pdhCpuPowerCounter, PdhFmtDouble, out _, out var val) == 0 &&
                    val.CStatus == 0 &&
                    val.DoubleValue >= 0)
                {
                    return Math.Round(val.DoubleValue / 1000.0, 1);
                }
            }
            catch
            {
            }

            return null;
        }
    }

    public static void Shutdown()
    {
        lock (PdhLock)
        {
            if (_pdhQuery != IntPtr.Zero)
            {
                try { PdhCloseQuery(_pdhQuery); } catch { }
                _pdhQuery = IntPtr.Zero;
                _pdhCpuPowerCounter = IntPtr.Zero;
                _pdhPrimed = false;
            }
        }
        lock (LhmLock)
        {
            try
            {
                _lhmComputer?.Close();
            }
            catch
            {
            }
            _lhmComputer = null;
            _lhmCpu = null;
            _lhmCpuPackagePower = null;
        }
    }

    private static string ReadCpuNameUncached()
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
        lock (CpuPowerLock)
        {
            if (CallNtPowerInformation(ProcessorInformation, IntPtr.Zero, 0, ProcessorBuffer, ProcessorBufferSize) != 0)
                return null;

            ulong totalMHz = 0;
            uint measuredProcessors = 0;
            foreach (var processor in ProcessorBuffer)
            {
                if (processor.CurrentMhz == 0)
                    continue;
                totalMHz += processor.CurrentMhz;
                measuredProcessors++;
            }

            return measuredProcessors == 0 ? null : (uint)Math.Round((double)totalMHz / measuredProcessors);
        }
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
        uint? frequencyMHz = null;

        if (_getClock is not null && _getClock(_gpuHandle, GraphicsClock, out var clockMHz) == 0)
            frequencyMHz = clockMHz;
        if (_getUtilization is not null && _getUtilization(_gpuHandle, out var utilization) == 0)
            usage = Math.Clamp(utilization.Gpu, 0, 100);
        if (_getPower is not null && _getPower(_gpuHandle, out var milliwatts) == 0)
        {
            var watts = milliwatts / 1000.0;
            // Filter out transient D3cold wake-up / invalid sentinel power readings (e.g. 590W on a laptop GPU).
            if (watts is >= 0.0 and <= 250.0)
                power = watts;
        }
        if (_getTemperature is not null && _getTemperature(_gpuHandle, 0, out var degrees) == 0 && degrees is >= 10 and <= 105)
            temperature = (int)degrees;
        if (_getMemory is not null && _getMemory(_gpuHandle, out var gpuMemory) == 0 && gpuMemory.Total > 0)
            memory = new MemoryTelemetry(gpuMemory.Used * 100.0 / gpuMemory.Total, gpuMemory.Used, gpuMemory.Total);

        return new GpuTelemetry(_gpuName, frequencyMHz, usage, power, temperature, memory);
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
            var getName = GetExport<NvmlNameDelegate>(_nvmlLibrary, "nvmlDeviceGetName");
            if (getName is not null)
            {
                var buffer = new StringBuilder(128);
                if (getName(_gpuHandle, buffer, (uint)buffer.Capacity) == 0)
                    _gpuName = buffer.ToString();
            }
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
