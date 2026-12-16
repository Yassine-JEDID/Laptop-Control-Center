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
    public string[] FavoriteColors { get; init; } = Array.Empty<string>();
}

internal static class AppStateStore
{
    private static readonly string Folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
        "ControlCenter");

    private static readonly string LastStatePath = Path.Combine(Folder, "last_state.json");
    private static readonly string SettingsPath = Path.Combine(Folder, "settings.json");
    private static readonly string EcStatePath = Path.Combine(Folder, "ec_state.json");
    private static readonly string ProfilesPath = Path.Combine(Folder, "profiles.json");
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

            if (TryRead(LastStatePath, out var last))
            {
                r = ReadByte(last, "r", r);
                g = ReadByte(last, "g", g);
                b = ReadByte(last, "b", b);
                brightness = ReadInt(last, "brightness", brightness);
                effect = ReadString(last, "effect", effect);
                speed = ReadDouble(last, "speed", speed);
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
            var favoriteColors = Array.Empty<string>();

            if (TryRead(SettingsPath, out var settings))
            {
                fanMode = ReadInt(settings, "fan_mode", fanMode);
                fanOffset = ReadInt(settings, "fan_offset", fanOffset);
                rgbEnabled = ReadBool(settings, "rgb_enabled", rgbEnabled);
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
                favoriteColors = ReadHexColors(settings, "favorite_colors", favoriteColors);
            }
            if (themeMode is not ("light" or "dark" or "system" or "custom"))
                themeMode = "system";

            if (TryRead(Path.Combine(Folder, "ec_state.json"), out var ec))
            {
                fanMode = ReadInt(ec, "fan_mode", fanMode);
                fanOffset = ReadInt(ec, "fan_offset", fanOffset);
                rgbEnabled = ReadBool(ec, "rgb_on", rgbEnabled);
                powerMode = ReadInt(ec, "power_mode", powerMode);
            }

            return new AppState
            {
                R = r,
                G = g,
                B = b,
                Brightness = brightness,
                Effect = effect,
                Speed = speed,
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
                FavoriteColors = favoriteColors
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
        lock (Sync)
        {
            Directory.CreateDirectory(Folder);
            var value = new
            {
                r = state.R,
                g = state.G,
                b = state.B,
                brightness = state.Brightness,
                effect = state.Effect,
                speed = state.Speed
            };
            File.WriteAllText(LastStatePath, JsonSerializer.Serialize(value, new JsonSerializerOptions { WriteIndented = true }));
        }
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
            map["favorite_colors"] = JsonSerializer.SerializeToElement(state.FavoriteColors);

            File.WriteAllText(SettingsPath, JsonSerializer.Serialize(map, new JsonSerializerOptions { WriteIndented = true }));

            var ecState = new Dictionary<string, JsonElement>();
            if (TryRead(EcStatePath, out var existingState) && existingState.ValueKind == JsonValueKind.Object)
            {
                foreach (var property in existingState.EnumerateObject())
                    ecState[property.Name] = property.Value.Clone();
            }

            ecState["rgb_r"] = JsonSerializer.SerializeToElement(state.R);
            ecState["rgb_g"] = JsonSerializer.SerializeToElement(state.G);
            ecState["rgb_b"] = JsonSerializer.SerializeToElement(state.B);
            ecState["brightness"] = JsonSerializer.SerializeToElement(state.Brightness);
            ecState["effect"] = JsonSerializer.SerializeToElement(state.Effect);
            ecState["rgb_on"] = JsonSerializer.SerializeToElement(state.RgbEnabled);
            ecState["fan_mode"] = JsonSerializer.SerializeToElement(state.FanMode);
            ecState["fan_offset"] = JsonSerializer.SerializeToElement(state.FanOffset);
            ecState["power_mode"] = JsonSerializer.SerializeToElement(state.PowerMode);
            File.WriteAllText(EcStatePath, JsonSerializer.Serialize(ecState, new JsonSerializerOptions { WriteIndented = true }));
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
