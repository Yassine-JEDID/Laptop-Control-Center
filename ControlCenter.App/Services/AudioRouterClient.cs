using System.IO;
using System.Runtime.InteropServices;

namespace ControlCenter.App;

internal sealed record AudioOutputDevice(string Id, string Name, float Volume, bool IsDefault);

internal static class AudioRouterClient
{
    private const string DllName = "audio_router.dll";
    private static bool _loaded;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct NativeAudioDeviceInfo
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        public string Id;

        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        public string Name;

        public float Volume;
        public int IsDefault;
    }

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern int audio_init();

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern void audio_shutdown();

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern int audio_list_outputs([Out] NativeAudioDeviceInfo[] outDevices, int maxDevices);

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode)]
    private static extern int audio_set_device_volume(string deviceId, float volume);

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode)]
    private static extern int audio_set_default_device(string deviceId);

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern int audio_start_routing(IntPtr[] targetIds, float[] volumes, int[] delaysMs, int count);

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern void audio_stop_routing();

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode)]
    private static extern int audio_update_target(string deviceId, float volume, int delayMs);

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern int audio_is_routing();

    [DllImport(DllName, CallingConvention = CallingConvention.Cdecl)]
    private static extern int audio_consume_device_lost();

    public static bool IsAvailable => _loaded;

    public static bool Init()
    {
        if (_loaded) return true;
        try
        {
            var dllPath = Path.Combine(AppContext.BaseDirectory, DllName);
            if (!File.Exists(dllPath))
            {
                var repoPath = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "src", "native", DllName));
                if (File.Exists(repoPath))
                    NativeLibrary.Load(repoPath);
            }
            if (audio_init() != 0)
            {
                _loaded = true;
                return true;
            }
        }
        catch
        {
            _loaded = false;
        }
        return false;
    }

    public static void Shutdown()
    {
        if (!_loaded) return;
        try { audio_shutdown(); } catch { }
        _loaded = false;
    }

    public static List<AudioOutputDevice> ListOutputs()
    {
        var list = new List<AudioOutputDevice>();
        if (!Init()) return list;
        try
        {
            var buffer = new NativeAudioDeviceInfo[16];
            var count = audio_list_outputs(buffer, buffer.Length);
            for (var i = 0; i < count; i++)
            {
                var item = buffer[i];
                if (string.IsNullOrWhiteSpace(item.Id)) continue;
                list.Add(new AudioOutputDevice(
                    item.Id,
                    string.IsNullOrWhiteSpace(item.Name) ? "Audio Output" : item.Name,
                    Math.Clamp(item.Volume, 0f, 1f),
                    item.IsDefault != 0));
            }
        }
        catch
        {
        }
        return list;
    }

    public static bool SetDeviceVolume(string deviceId, float volume)
    {
        if (!Init() || string.IsNullOrWhiteSpace(deviceId)) return false;
        try
        {
            return audio_set_device_volume(deviceId, Math.Clamp(volume, 0f, 1f)) != 0;
        }
        catch
        {
            return false;
        }
    }

    public static bool SetDefaultDevice(string deviceId)
    {
        if (!Init() || string.IsNullOrWhiteSpace(deviceId)) return false;
        try
        {
            return audio_set_default_device(deviceId) != 0;
        }
        catch
        {
            return false;
        }
    }

    public static bool StartRouting(IReadOnlyList<(string Id, float Volume, int DelayMs)> targets)
    {
        if (!Init() || targets.Count == 0) return false;
        var ptrs = new IntPtr[targets.Count];
        var vols = new float[targets.Count];
        var delays = new int[targets.Count];
        try
        {
            for (var i = 0; i < targets.Count; i++)
            {
                ptrs[i] = Marshal.StringToHGlobalUni(targets[i].Id);
                vols[i] = Math.Clamp(targets[i].Volume, 0f, 1f);
                delays[i] = Math.Clamp(targets[i].DelayMs, 0, 500);
            }
            return audio_start_routing(ptrs, vols, delays, targets.Count) != 0;
        }
        catch
        {
            return false;
        }
        finally
        {
            for (var i = 0; i < ptrs.Length; i++)
            {
                if (ptrs[i] != IntPtr.Zero)
                    Marshal.FreeHGlobal(ptrs[i]);
            }
        }
    }

    public static void StopRouting()
    {
        if (!_loaded) return;
        try { audio_stop_routing(); } catch { }
    }

    public static bool UpdateTarget(string deviceId, float volume, int delayMs)
    {
        if (!_loaded || string.IsNullOrWhiteSpace(deviceId)) return false;
        try
        {
            return audio_update_target(deviceId, Math.Clamp(volume, 0f, 1f), Math.Clamp(delayMs, 0, 500)) != 0;
        }
        catch
        {
            return false;
        }
    }

    public static bool IsRouting()
    {
        if (!_loaded) return false;
        try { return audio_is_routing() != 0; } catch { return false; }
    }

    public static bool ConsumeDeviceLost()
    {
        if (!_loaded) return false;
        try { return audio_consume_device_lost() != 0; } catch { return false; }
    }
}
