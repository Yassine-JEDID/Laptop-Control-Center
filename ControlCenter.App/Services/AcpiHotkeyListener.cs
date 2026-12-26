using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace ControlCenter.App;

/// <summary>
/// Receives interrupt-driven Fn-key events directly from the Clevo ACPI bridge
/// driver (ACPI\CLV0001) via IOCTL 0x322404 (register event) and 0x322408 (read code).
/// </summary>
internal static class AcpiHotkeyListener
{
    private const uint IoctlRegister = 0x322404;
    private const uint IoctlGetEvent = 0x322408;
    private const uint GenericRead = 0x80000000;
    private const uint GenericWrite = 0x40000000;
    private const uint FileShareRead = 1;
    private const uint FileShareWrite = 2;
    private const uint OpenExisting = 3;
    private static readonly Guid InterfaceGuid = new("86994c74-ad43-4812-b7e7-0c420b5c5fd7");
    private const string FallbackPath = @"\\?\ACPI#CLV0001#1#{86994c74-ad43-4812-b7e7-0c420b5c5fd7}";

    private static readonly ManualResetEvent StopEvent = new(false);
    private static Thread? _thread;

    public static event Action<int>? EventReceived;

    public static bool IsListening { get; private set; }

    public static void Start()
    {
        if (_thread is not null) return;
        StopEvent.Reset();
        _thread = new Thread(ListenLoop)
        {
            IsBackground = true,
            Name = "AcpiFnHotkeys"
        };
        _thread.Start();
    }

    public static void Restart()
    {
        var previous = _thread;
        StopEvent.Set();
        previous?.Join(1500);
        _thread = null;
        IsListening = false;
        Start();
    }

    public static void Shutdown()
    {
        StopEvent.Set();
        _thread = null;
        IsListening = false;
    }

    private static void ListenLoop()
    {
        var path = FindDevicePath() ?? FallbackPath;
        using var device = CreateFileW(
            path,
            GenericRead | GenericWrite,
            FileShareRead | FileShareWrite,
            IntPtr.Zero,
            OpenExisting,
            0,
            IntPtr.Zero);

        if (device.IsInvalid)
        {
            IsListening = false;
            _thread = null;
            return;
        }

        using var hardwareEvent = new ManualResetEvent(false);
        var registerBuf = Marshal.AllocHGlobal(IntPtr.Size);
        var outputBuf = Marshal.AllocHGlobal(8);
        try
        {
            Marshal.WriteIntPtr(registerBuf, hardwareEvent.SafeWaitHandle.DangerousGetHandle());
            if (!DeviceIoControl(device, IoctlRegister, registerBuf, IntPtr.Size, IntPtr.Zero, 0, out _, IntPtr.Zero))
            {
                IsListening = false;
                return;
            }

            IsListening = true;
            var handles = new WaitHandle[] { StopEvent, hardwareEvent };
            while (WaitHandle.WaitAny(handles) == 1)
            {
                hardwareEvent.Reset();
                Marshal.WriteInt64(outputBuf, 0);
                if (!DeviceIoControl(device, IoctlGetEvent, IntPtr.Zero, 0, outputBuf, 8, out _, IntPtr.Zero))
                    continue;

                var code = (int)Marshal.ReadInt64(outputBuf);
                try
                {
                    EventReceived?.Invoke(code);
                }
                catch
                {
                }
            }
        }
        finally
        {
            IsListening = false;
            Marshal.FreeHGlobal(registerBuf);
            Marshal.FreeHGlobal(outputBuf);
            if (_thread == Thread.CurrentThread)
                _thread = null;
        }
    }

    private static string? FindDevicePath()
    {
        try
        {
            var guid = InterfaceGuid;
            if (CM_Get_Device_Interface_List_SizeW(out var length, ref guid, null, 0) != 0 || length <= 1)
                return null;

            var buffer = new char[length];
            if (CM_Get_Device_Interface_ListW(ref guid, null, buffer, length, 0) != 0)
                return null;

            return new string(buffer)
                .Split('\0', StringSplitOptions.RemoveEmptyEntries)
                .FirstOrDefault();
        }
        catch
        {
            return null;
        }
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFileW(
        string name,
        uint access,
        uint share,
        IntPtr security,
        uint creation,
        uint flags,
        IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DeviceIoControl(
        SafeFileHandle device,
        uint code,
        IntPtr inBuf,
        int inSize,
        IntPtr outBuf,
        int outSize,
        out int returned,
        IntPtr overlapped);

    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)]
    private static extern int CM_Get_Device_Interface_List_SizeW(
        out int length,
        ref Guid interfaceClass,
        string? deviceId,
        int flags);

    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)]
    private static extern int CM_Get_Device_Interface_ListW(
        ref Guid interfaceClass,
        string? deviceId,
        char[] buffer,
        int length,
        int flags);
}
