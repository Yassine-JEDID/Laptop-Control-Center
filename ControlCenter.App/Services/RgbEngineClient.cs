using System.IO;
using System.Runtime.InteropServices;

namespace ControlCenter.App;

/// <summary>
/// Thin P/Invoke bridge to the native C RGB engine (rgb_engine.dll).
/// Runs all keyboard effects, screen capture, and white-passing EMA filtering
/// on a dedicated native thread.
/// </summary>
internal static class RgbEngineClient
{
    public static bool IsAvailable { get; private set; }

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode)]
    private static extern int rgb_init(string dchuDllPath);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_shutdown();

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Ansi)]
    private static extern void rgb_set_effect(string effectName);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_set_color(byte r, byte g, byte b, int persist);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_set_speed(double speed);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_set_brightness(byte brightness, int persist);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_set_enabled(int enabled);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_set_background_mode(int background);

    [DllImport("rgb_engine.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void rgb_get_live_state(out byte r, out byte g, out byte b, out double level);

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool SetDllDirectory(string lpPathName);

    public static bool Init()
    {
        if (IsAvailable) return true;
        try
        {
            var enginePath = ResolvePath("rgb_engine.dll", Path.Combine("src", "native", "rgb_engine.dll"));
            if (File.Exists(enginePath))
                SetDllDirectory(Path.GetDirectoryName(enginePath) ?? AppContext.BaseDirectory);

            var dchuPath = ResolvePath("InsydeDCHU.dll", Path.Combine("src", "core", "InsydeDCHU.dll"));
            IsAvailable = rgb_init(dchuPath) != 0;
        }
        catch
        {
            IsAvailable = false;
        }
        return IsAvailable;
    }

    public static void Shutdown()
    {
        if (!IsAvailable) return;
        IsAvailable = false;
        try { rgb_shutdown(); } catch { }
    }

    public static void SetEffect(string effectName)
    {
        if (IsAvailable) rgb_set_effect(effectName);
    }

    public static void SetColor(byte r, byte g, byte b, bool persist)
    {
        if (IsAvailable) rgb_set_color(r, g, b, persist ? 1 : 0);
    }

    public static void SetSpeed(double speed)
    {
        if (IsAvailable) rgb_set_speed(speed);
    }

    public static void SetBrightness(byte brightness, bool persist = true)
    {
        if (IsAvailable) rgb_set_brightness(brightness, persist ? 1 : 0);
    }

    public static void SetEnabled(bool enabled)
    {
        if (IsAvailable) rgb_set_enabled(enabled ? 1 : 0);
    }

    public static void SetBackgroundMode(bool background)
    {
        if (IsAvailable)
        {
            try { rgb_set_background_mode(background ? 1 : 0); } catch { }
        }
    }

    public static bool TryGetLiveState(out byte r, out byte g, out byte b, out double level)
    {
        if (IsAvailable)
        {
            rgb_get_live_state(out r, out g, out b, out level);
            return true;
        }
        r = g = b = 0;
        level = 1.0;
        return false;
    }

    private static string ResolvePath(string localName, string repoRelative)
    {
        var local = Path.Combine(AppContext.BaseDirectory, localName);
        if (File.Exists(local)) return local;

        var repoPath = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", repoRelative));
        return File.Exists(repoPath) ? repoPath : localName;
    }
}
