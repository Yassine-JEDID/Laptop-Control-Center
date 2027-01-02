using System.IO;
using System.Globalization;
using System.Text.Json;

namespace ControlCenter.App;

internal sealed record AppState
{
    public byte R { get; init; } = 255;
    public byte G { get; init; } = 60;
    public byte B { get; init; } = 180;
    public int Brightness { get; init; } = 200;
    public string Effect { get; init; } = "static";
    public double Speed { get; init; } = 2.0;
    public Dictionary<string, double> EffectSpeeds { get; init; } = new(StringComparer.OrdinalIgnoreCase);
    public int FanMode { get; init; } = 0;
    public int FanOffset { get; init; } = 0;
    public bool RgbEnabled { get; init; } = true;
    public int PowerMode { get; init; } = 2;
    public bool BootEffectEnabled { get; init; } = true;
    public int SleepTimer { get; init; } = 0;
    public bool IdleRgbEnabled { get; init; } = true;
    public bool BatteryPowerSave { get; init; } = true;
    public int IdleT1 { get; init; } = 60;
    public int IdleT2 { get; init; } = 300;
    public byte AccentR { get; init; } = 77;
    public byte AccentG { get; init; } = 216;
    public byte AccentB { get; init; } = 166;
    public byte BackgroundR { get; init; } = 32;
    public byte BackgroundG { get; init; } = 32;
    public byte BackgroundB { get; init; } = 32;
    public string ThemeMode { get; init; } = "system";
    public bool StartOnBoot { get; init; }
    public bool TouchpadEnabled { get; init; } = true;
    public bool CameraEnabled { get; init; } = true;
    public bool WinKeyLocked { get; init; }
    public bool SwapWinFn { get; init; }
    public bool FnKeyLocked { get; init; }
    public bool AirplaneMode { get; init; }
    public int BlueLightFilter { get; init; }
    public int FullChargeRestoreLower { get; init; }
    public int FullChargeRestoreUpper { get; init; }
    public bool BatteryChargeEnabled { get; init; }
    public int BatteryChargeLower { get; init; } = 70;
    public int BatteryChargeUpper { get; init; } = 80;
    public string[] FavoriteColors { get; init; } = Array.Empty<string>();
    public bool SeparateFanCurves { get; init; }
    public int[] CpuFanCurve { get; init; } = [15, 25, 35, 50, 70, 85, 100];
    public int[] GpuFanCurve { get; init; } = [15, 25, 35, 50, 70, 85, 100];
    public long IgnoreUpdatesUntilUnix { get; init; }
}

internal static class AppStateStore
{
    private static readonly string Folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
        "ControlCenter");

    private static readonly string LegacyLastStatePath = Path.Combine(Folder, "last_state.json");
    private static readonly string SettingsPath = Path.Combine(Folder, "settings.json");
    private static readonly string ProfilesPath = Path.Combine(Folder, "profiles.json");
    private static readonly JsonSerializerOptions IndentedJsonOptions = new() { WriteIndented = true };
    private static readonly object Sync = new();

    public static AppState Load()
    {
        lock (Sync)
        {
            Directory.CreateDirectory(Folder);
            byte r = 255, g = 60, b = 180;
            var brightness = 200;
            var effect = "static";
            var speed = 2.0;
            var effectSpeeds = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);

            if (TryRead(LegacyLastStatePath, out var last))
            {
                r = ReadByte(last, "r", r);
                g = ReadByte(last, "g", g);
                b = ReadByte(last, "b", b);
                brightness = ReadInt(last, "brightness", brightness);
                effect = ReadString(last, "effect", effect);
                speed = ReadDouble(last, "speed", speed);
                effectSpeeds = ReadDoubleMap(last, "effect_speeds", effectSpeeds);
            }

            var fanMode = 0;
            var fanOffset = 0;
            var rgbEnabled = true;
            var powerMode = 2;
            var bootEffect = true;
            var sleepTimer = 0;
            var idleRgb = true;
            var batteryPowerSave = true;
            var idleT1 = 60;
            var idleT2 = 300;
            var accentR = (byte)77;
            var accentG = (byte)216;
            var accentB = (byte)166;
            var backgroundR = (byte)32;
            var backgroundG = (byte)32;
            var backgroundB = (byte)32;
            var themeMode = "system";
            var startOnBoot = false;
            var touchpadEnabled = true;
            var cameraEnabled = true;
            var winKeyLocked = false;
            var swapWinFn = false;
            var fnKeyLocked = false;
            var airplaneMode = false;
            var blueLightFilter = 0;
            var fullChargeRestoreLower = 0;
            var fullChargeRestoreUpper = 0;
            var favoriteColors = Array.Empty<string>();
            var batteryChargeEnabled = false;
            var batteryChargeLower = 70;
            var batteryChargeUpper = 80;
            var separateFanCurves = false;
            var cpuFanCurve = new[] { 15, 25, 35, 50, 70, 85, 100 };
            var gpuFanCurve = new[] { 15, 25, 35, 50, 70, 85, 100 };
            var ignoreUpdatesUntilUnix = 0L;

            var settingsLoaded = TryRead(SettingsPath, out var settings);
            if (settingsLoaded)
            {
                r = ReadByte(settings, "r", r);
                g = ReadByte(settings, "g", g);
                b = ReadByte(settings, "b", b);
                brightness = ReadInt(settings, "brightness", brightness);
                effect = ReadString(settings, "effect", effect);
                speed = ReadDouble(settings, "speed", speed);
                effectSpeeds = ReadDoubleMap(settings, "effect_speeds", effectSpeeds);
                fanMode = ReadInt(settings, "fan_mode", fanMode);
                fanOffset = ReadInt(settings, "fan_offset", fanOffset);
                rgbEnabled = ReadBool(settings, "rgb_enabled", ReadBool(settings, "rgb_on", rgbEnabled));
                powerMode = ReadInt(settings, "power_mode", powerMode);
                bootEffect = ReadBool(settings, "boot_effect_enabled", bootEffect);
                sleepTimer = ReadInt(settings, "sleep_timer", sleepTimer);
                idleRgb = ReadBool(settings, "idle_rgb_enabled", idleRgb);
                batteryPowerSave = ReadBool(settings, "battery_powersave", batteryPowerSave);
                idleT1 = ReadInt(settings, "idle_t1", idleT1);
                idleT2 = ReadInt(settings, "idle_t2", idleT2);
                accentR = ReadByte(settings, "accent_r", accentR);
                accentG = ReadByte(settings, "accent_g", accentG);
                accentB = ReadByte(settings, "accent_b", accentB);
                backgroundR = ReadByte(settings, "background_r", backgroundR);
                backgroundG = ReadByte(settings, "background_g", backgroundG);
                backgroundB = ReadByte(settings, "background_b", backgroundB);
                themeMode = ReadString(settings, "theme_mode", themeMode);
                startOnBoot = ReadBool(settings, "start_on_boot", startOnBoot);
                touchpadEnabled = ReadBool(settings, "touchpad_enabled", touchpadEnabled);
                cameraEnabled = ReadBool(settings, "camera_enabled", cameraEnabled);
                winKeyLocked = ReadBool(settings, "win_key_locked", winKeyLocked);
                swapWinFn = ReadBool(settings, "swap_win_fn", swapWinFn);
                fnKeyLocked = ReadBool(settings, "fn_key_locked", fnKeyLocked);
                airplaneMode = ReadBool(settings, "airplane_mode", airplaneMode);
                blueLightFilter = ReadInt(settings, "blue_light_filter", blueLightFilter);
                fullChargeRestoreLower = ReadInt(settings, "full_charge_restore_lower", fullChargeRestoreLower);
                fullChargeRestoreUpper = ReadInt(settings, "full_charge_restore_upper", fullChargeRestoreUpper);
                favoriteColors = ReadHexColors(settings, "favorite_colors", favoriteColors);
                batteryChargeEnabled = ReadBool(settings, "battery_charge_enabled", batteryChargeEnabled);
                batteryChargeLower = ReadInt(settings, "battery_charge_lower", batteryChargeLower);
                batteryChargeUpper = ReadInt(settings, "battery_charge_upper", batteryChargeUpper);
                separateFanCurves = ReadBool(settings, "separate_fan_curves", separateFanCurves);
                cpuFanCurve = ReadFanCurve(settings, "cpu_fan_curve", cpuFanCurve);
                gpuFanCurve = ReadFanCurve(settings, "gpu_fan_curve", gpuFanCurve);
                if (settings.TryGetProperty("ignore_updates_until_unix", out var ignoreProp) && ignoreProp.TryGetInt64(out var ignoreVal))
                    ignoreUpdatesUntilUnix = ignoreVal;
            }
            if (themeMode is not ("light" or "dark" or "system" or "custom"))
                themeMode = "system";

            if (!settingsLoaded && TryRead(Path.Combine(Folder, "ec_state.json"), out var ec))
            {
                fanMode = ReadInt(ec, "fan_mode", fanMode);
                fanOffset = ReadInt(ec, "fan_offset", fanOffset);
                rgbEnabled = ReadBool(ec, "rgb_on", rgbEnabled);
                powerMode = ReadInt(ec, "power_mode", powerMode);
                batteryChargeEnabled = ReadBool(ec, "battery_charge_enabled", batteryChargeEnabled);
                batteryChargeLower = ReadInt(ec, "battery_charge_lower", batteryChargeLower);
                batteryChargeUpper = ReadInt(ec, "battery_charge_upper", batteryChargeUpper);
            }

            return new AppState
            {
                R = r,
                G = g,
                B = b,
                Brightness = brightness,
                Effect = effect,
                Speed = speed,
                EffectSpeeds = effectSpeeds,
                FanMode = fanMode,
                FanOffset = fanOffset,
                RgbEnabled = rgbEnabled,
                PowerMode = powerMode,
                BootEffectEnabled = bootEffect,
                SleepTimer = sleepTimer,
                IdleRgbEnabled = idleRgb,
                BatteryPowerSave = batteryPowerSave,
                IdleT1 = idleT1,
                IdleT2 = idleT2,
                AccentR = accentR,
                AccentG = accentG,
                AccentB = accentB,
                BackgroundR = backgroundR,
                BackgroundG = backgroundG,
                BackgroundB = backgroundB,
                ThemeMode = themeMode,
                StartOnBoot = startOnBoot,
                TouchpadEnabled = touchpadEnabled,
                CameraEnabled = cameraEnabled,
                WinKeyLocked = winKeyLocked,
                SwapWinFn = swapWinFn,
                FnKeyLocked = fnKeyLocked,
                AirplaneMode = airplaneMode,
                BlueLightFilter = Math.Clamp(blueLightFilter, 0, 10),
                FullChargeRestoreLower = fullChargeRestoreLower,
                FullChargeRestoreUpper = fullChargeRestoreUpper,
                FavoriteColors = favoriteColors
                , BatteryChargeEnabled = batteryChargeEnabled
                , BatteryChargeLower = batteryChargeLower
                , BatteryChargeUpper = batteryChargeUpper
                , SeparateFanCurves = separateFanCurves
                , CpuFanCurve = cpuFanCurve
                , GpuFanCurve = gpuFanCurve
                , IgnoreUpdatesUntilUnix = ignoreUpdatesUntilUnix
            };
        }
    }

    public static Dictionary<string, JsonElement> LoadProfiles()
    {
        lock (Sync)
        {
            if (!TryRead(ProfilesPath, out var root) || root.ValueKind != JsonValueKind.Object)
                return new Dictionary<string, JsonElement>();
            var result = new Dictionary<string, JsonElement>();
            foreach (var property in root.EnumerateObject())
                result[property.Name] = property.Value.Clone();
            return result;
        }
    }

    public static void SaveProfiles(Dictionary<string, JsonElement> profiles)
    {
        lock (Sync)
        {
            Directory.CreateDirectory(Folder);
            var map = profiles.ToDictionary(pair => pair.Key, pair => pair.Value);
            File.WriteAllText(ProfilesPath, JsonSerializer.Serialize(map, new JsonSerializerOptions { WriteIndented = true }));
        }
    }

    public static void SaveProfiles(Dictionary<string, Dictionary<string, object>> profiles)
        => SaveProfiles(profiles.ToDictionary(pair => pair.Key, pair => JsonSerializer.SerializeToElement(pair.Value)));

    public static void SaveLastState(AppState state)
    {
        UpdateSettings(state);
    }

    public static void UpdateSettings(AppState state)
    {
        lock (Sync)
        {
            Directory.CreateDirectory(Folder);
            var values = TryRead(SettingsPath, out var existing)
                ? existing.Clone()
                : JsonDocument.Parse("{}").RootElement.Clone();

            using var result = JsonDocument.Parse("{}");
            var map = new Dictionary<string, JsonElement>();
            foreach (var property in values.EnumerateObject())
                map[property.Name] = property.Value.Clone();

            map["fan_offset"] = JsonSerializer.SerializeToElement(state.FanOffset);
            map["fan_mode"] = JsonSerializer.SerializeToElement(state.FanMode);
            map["rgb_enabled"] = JsonSerializer.SerializeToElement(state.RgbEnabled);
            map["power_mode"] = JsonSerializer.SerializeToElement(state.PowerMode);
            map["boot_effect_enabled"] = JsonSerializer.SerializeToElement(state.BootEffectEnabled);
            map["sleep_timer"] = JsonSerializer.SerializeToElement(state.SleepTimer);
            map["idle_rgb_enabled"] = JsonSerializer.SerializeToElement(state.IdleRgbEnabled);
            map["battery_powersave"] = JsonSerializer.SerializeToElement(state.BatteryPowerSave);
            map["idle_t1"] = JsonSerializer.SerializeToElement(state.IdleT1);
            map["idle_t2"] = JsonSerializer.SerializeToElement(state.IdleT2);
            map["accent_r"] = JsonSerializer.SerializeToElement(state.AccentR);
            map["accent_g"] = JsonSerializer.SerializeToElement(state.AccentG);
            map["accent_b"] = JsonSerializer.SerializeToElement(state.AccentB);
            map["background_r"] = JsonSerializer.SerializeToElement(state.BackgroundR);
            map["background_g"] = JsonSerializer.SerializeToElement(state.BackgroundG);
            map["background_b"] = JsonSerializer.SerializeToElement(state.BackgroundB);
            map["theme_mode"] = JsonSerializer.SerializeToElement(state.ThemeMode);
            map["start_on_boot"] = JsonSerializer.SerializeToElement(state.StartOnBoot);
            map["touchpad_enabled"] = JsonSerializer.SerializeToElement(state.TouchpadEnabled);
            map["camera_enabled"] = JsonSerializer.SerializeToElement(state.CameraEnabled);
            map["win_key_locked"] = JsonSerializer.SerializeToElement(state.WinKeyLocked);
            map["swap_win_fn"] = JsonSerializer.SerializeToElement(state.SwapWinFn);
            map["fn_key_locked"] = JsonSerializer.SerializeToElement(state.FnKeyLocked);
            map["airplane_mode"] = JsonSerializer.SerializeToElement(state.AirplaneMode);
            map["blue_light_filter"] = JsonSerializer.SerializeToElement(state.BlueLightFilter);
            map["full_charge_restore_lower"] = JsonSerializer.SerializeToElement(state.FullChargeRestoreLower);
            map["full_charge_restore_upper"] = JsonSerializer.SerializeToElement(state.FullChargeRestoreUpper);
            map["favorite_colors"] = JsonSerializer.SerializeToElement(state.FavoriteColors);
            map["battery_charge_enabled"] = JsonSerializer.SerializeToElement(state.BatteryChargeEnabled);
            map["battery_charge_lower"] = JsonSerializer.SerializeToElement(state.BatteryChargeLower);
            map["battery_charge_upper"] = JsonSerializer.SerializeToElement(state.BatteryChargeUpper);
            map["separate_fan_curves"] = JsonSerializer.SerializeToElement(state.SeparateFanCurves);
            map["cpu_fan_curve"] = JsonSerializer.SerializeToElement(state.CpuFanCurve);
            map["gpu_fan_curve"] = JsonSerializer.SerializeToElement(state.GpuFanCurve);
            map["r"] = JsonSerializer.SerializeToElement(state.R);
            map["g"] = JsonSerializer.SerializeToElement(state.G);
            map["b"] = JsonSerializer.SerializeToElement(state.B);
            map["brightness"] = JsonSerializer.SerializeToElement(state.Brightness);
            map["effect"] = JsonSerializer.SerializeToElement(state.Effect);
            map["speed"] = JsonSerializer.SerializeToElement(state.Speed);
            map["effect_speeds"] = JsonSerializer.SerializeToElement(state.EffectSpeeds);
            map["ignore_updates_until_unix"] = JsonSerializer.SerializeToElement(state.IgnoreUpdatesUntilUnix);

            File.WriteAllText(SettingsPath, JsonSerializer.Serialize(map, IndentedJsonOptions));

            // settings.json is the single canonical application-state file.
        }
    }

    private static bool TryRead(string path, out JsonElement element)
    {
        element = default;
        try
        {
            if (!File.Exists(path))
                return false;
            using var document = JsonDocument.Parse(File.ReadAllText(path));
            element = document.RootElement.Clone();
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static byte ReadByte(JsonElement root, string name, byte fallback)
    {
        return root.TryGetProperty(name, out var value) && value.TryGetByte(out var result)
            ? result
            : fallback;
    }

    private static int ReadInt(JsonElement root, string name, int fallback)
    {
        return root.TryGetProperty(name, out var value) && value.TryGetInt32(out var result)
            ? result
            : fallback;
    }

    private static double ReadDouble(JsonElement root, string name, double fallback)
    {
        return root.TryGetProperty(name, out var value) && value.TryGetDouble(out var result)
            ? result
            : fallback;
    }

    private static Dictionary<string, double> ReadDoubleMap(JsonElement root, string name, Dictionary<string, double> fallback)
    {
        if (!root.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.Object)
            return fallback;
        var result = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
        foreach (var property in value.EnumerateObject())
            if (property.Value.TryGetDouble(out var speed))
                result[property.Name] = Math.Clamp(speed, 0.1, 3.0);
        return result;
    }

    private static int[] ReadFanCurve(JsonElement root, string name, int[] fallback)
    {
        if (!root.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != fallback.Length)
            return fallback;
        var curve = new int[fallback.Length];
        var index = 0;
        foreach (var item in value.EnumerateArray())
        {
            if (!item.TryGetInt32(out var duty))
                return fallback;
            curve[index++] = Math.Clamp(duty, 0, 100);
        }
        return curve;
    }

    private static bool ReadBool(JsonElement root, string name, bool fallback)
    {
        return root.TryGetProperty(name, out var value) && value.ValueKind is JsonValueKind.True or JsonValueKind.False
            ? value.GetBoolean()
            : fallback;
    }

    private static string ReadString(JsonElement root, string name, string fallback)
    {
        return root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? fallback
            : fallback;
    }

    private static string[] ReadHexColors(JsonElement root, string name, string[] fallback)
    {
        if (!root.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.Array)
            return fallback;

        return value.EnumerateArray()
            .Where(item => item.ValueKind == JsonValueKind.String)
            .Select(item => item.GetString())
            .OfType<string>()
            .Where(color => color.Length == 7 &&
                            color[0] == '#' &&
                            uint.TryParse(color.AsSpan(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out _))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToArray();
    }
}
