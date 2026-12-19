using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;
using System.Text;
using System.Text.Json;

namespace ControlCenter.App;

internal sealed class HardwarePipeClient : IDisposable
{
    private readonly object _sync = new();
    private bool _nativeLoaded;
    private static readonly string IpcLogPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
        "ControlCenter",
        "ipc.log");

    public string? LastError { get; private set; }

    [DllImport("InsydeDCHU.dll", EntryPoint = "SetDCHU_Data", CallingConvention = CallingConvention.StdCall)]
    private static extern int SetDCHUDataNative(int command, byte[] buffer, int length);

    [DllImport("InsydeDCHU.dll", EntryPoint = "WriteAppSettings", CallingConvention = CallingConvention.StdCall)]
    private static extern int WriteAppSettingsNative(int page, int offset, int length, byte[] buffer);

    [DllImport("InsydeDCHU.dll", EntryPoint = "ReadAppSettings", CallingConvention = CallingConvention.StdCall)]
    private static extern int ReadAppSettingsNative(int page, int offset, int length, byte[] buffer);

    [DllImport("InsydeDCHU.dll", EntryPoint = "GetDCHU_Data_Buffer", CallingConvention = CallingConvention.StdCall)]
    private static extern int GetDCHUDataBufferNative(int command, byte[] buffer);

    [DllImport("InsydeDCHU.dll", EntryPoint = "SetDCHU_DataEx", CallingConvention = CallingConvention.StdCall)]
    private static extern int SetDCHUDataExNative(
        int command,
        byte[] buffer,
        int length,
        [Out] byte[] outputA,
        [Out] byte[] outputB,
        int outputCapacity,
        ref int outputLength,
        ref int outputStatus);

    [DllImport("InsydeDCHU.dll", EntryPoint = "GetDCHU_Data_Integer", CallingConvention = CallingConvention.StdCall)]
    private static extern int GetDCHUDataIntegerNative(int command, out int value);

    private static string ResolveDllPath()
    {
        var dll = Path.Combine(AppContext.BaseDirectory, "InsydeDCHU.dll");
        if (File.Exists(dll)) return dll;

        var workspaceDll = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "src", "core", "InsydeDCHU.dll"));
        return File.Exists(workspaceDll) ? workspaceDll : "InsydeDCHU.dll";
    }

    private void EnsureNativeLoaded()
    {
        if (_nativeLoaded) return;
        var dll = ResolveDllPath();
        if (!File.Exists(dll) && dll != "InsydeDCHU.dll")
        {
            LastError = "InsydeDCHU.dll not found";
            return;
        }

        SetDllDirectory(Path.GetDirectoryName(dll) ?? string.Empty);
        _nativeLoaded = true;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetDllDirectory(string lpPathName);

    private static void SetBytes(int command, params byte[] values)
    {
        SetDCHUDataNative(command, values, values.Length);
    }

    private static void WriteBytes(int page, int offset, params byte[] values)
    {
        WriteAppSettingsNative(page, offset, values.Length, values);
    }

    private static byte[] ReadBytes(int page, int offset, int length)
    {
        var bytes = new byte[length];
        ReadAppSettingsNative(page, offset, length, bytes);
        return bytes;
    }

    public bool TryConnect()
    {
        lock (_sync)
        {
            EnsureNativeLoaded();
            return _nativeLoaded;
        }
    }

    public bool TryReadFnState(out int fnEvent, out byte ecBrightness)
    {
        fnEvent = 0;
        ecBrightness = 0;
        lock (_sync)
        {
            if (!TryConnect())
                return false;

            try
            {
                GetDCHUDataIntegerNative(1, out var rawEvent);
                fnEvent = rawEvent & 0xFF;
                var app = ReadBytes(2, 35, 1);
                ecBrightness = app.Length > 0 ? app[0] : (byte)0;
                return true;
            }
            catch
            {
                return false;
            }
        }
    }

    public JsonElement? Send(object command)
    {
        lock (_sync)
        {
            if (!TryConnect())
                return null;

            try
            {
                var payload = JsonSerializer.SerializeToElement(command);
                var cmd = payload.GetProperty("cmd").GetString() ?? "";
                var persistRgb = cmd != "SET_RGB" ||
                    !payload.TryGetProperty("persist", out var persistProp) ||
                    persistProp.ValueKind != JsonValueKind.False;
                if (cmd != "GET_RGB" && (cmd != "SET_RGB" || persistRgb))
                    WriteIpcLog("SEND_NATIVE", payload.GetRawText());

                switch (cmd)
                {
                    case "PING":
                        return JsonResult(true, new Dictionary<string, object> { ["pong"] = true });
                    case "SET_RGB":
                        var red = (byte)payload.GetProperty("r").GetInt32();
                        var green = (byte)payload.GetProperty("g").GetInt32();
                        var blue = (byte)payload.GetProperty("b").GetInt32();
                        SetBytes(103, green, red, blue, 240);
                        if (persistRgb)
                        {
                            WriteBytes(2, 81, red, green, blue);
                            WriteBytes(2, 32, 8);
                        }
                        return JsonResult(true);
                    case "SET_BRIGHTNESS":
                        var brightness = (byte)payload.GetProperty("value").GetInt32();
                        SetBytes(103, brightness, 0, 0, 244);
                        WriteBytes(2, 35, brightness);
                        return JsonResult(true);
                    case "SET_FAN":
                        var fanMode = payload.GetProperty("mode").GetInt32();
                        if (fanMode != 6)
                            SetBytes(105, 0x0F, 0, 0, 0);
                        SetBytes(121, (byte)fanMode, 0, 0, 1);
                        WriteBytes(4, 5, (byte)fanMode);
                        return JsonResult(true);
                    case "SET_FAN_DUTY":
                        var cpuDuty = Math.Clamp(payload.GetProperty("cpu").GetInt32(), 0, 100);
                        var gpuDuty = Math.Clamp(payload.GetProperty("gpu").GetInt32(), 0, 100);
                        var cpuByte = (byte)Math.Clamp(Math.Round(cpuDuty / 100.0 * 255), 0, 255);
                        var gpuByte = (byte)Math.Clamp(Math.Round(gpuDuty / 100.0 * 255), 0, 255);
                        WriteBytes(4, 5, 6);
                        var dutyResult = SetDCHUDataNative(104, [cpuByte, gpuByte, 0, 0], 4);
                        return JsonResult(dutyResult >= 0, new Dictionary<string, object>
                        {
                            ["cpu"] = cpuDuty,
                            ["gpu"] = gpuDuty,
                            ["result"] = dutyResult
                        }, dutyResult < 0 ? $"Per-fan duty command failed ({dutyResult})" : null);
                    case "SET_FAN_AUTO_DUTY":
                        SetBytes(105, 0x0F, 0, 0, 0);
                        return JsonResult(true);
                    case "SET_FAN_OFFSET":
                        var fanOffset = payload.GetProperty("offset").GetInt32();
                        SetBytes(121, (byte)fanOffset, 0, 0, 14);
                        WriteBytes(4, 7, (byte)fanOffset);
                        return JsonResult(true);
                    case "FAN_ANTIDUST":
                        SetBytes(121, 1, 0, 0, 41);
                        return JsonResult(true);
                    case "SET_FAN_CUSTOM":
                        var points = payload.GetProperty("points");
                        if (points.GetArrayLength() != 3)
                            return JsonResult(false, null, "Expected 3 fan-curve points");
                        SetBytes(121, 6, 0, 0, 1);
                        WriteBytes(4, 5, 6);
                        var curve = new byte[256];
                        var d1 = points[0][1].GetInt32();
                        var t2 = points[1][0].GetInt32();
                        var d2 = points[1][1].GetInt32();
                        var t3 = points[2][0].GetInt32();
                        var d3 = points[2][1].GetInt32();
                        curve[2] = (byte)t2;
                        curve[3] = (byte)Math.Round(d2 / 100.0 * 255);
                        curve[4] = (byte)t3;
                        curve[5] = (byte)Math.Round(d3 / 100.0 * 255);
                        SetDCHUDataNative(14, curve, 256);
                        return JsonResult(true);
                    case "SET_POWER":
                        var powerMode = payload.GetProperty("mode").GetInt32();
                        SetBytes(121, (byte)powerMode, 0, 0, 25);
                        WriteBytes(1, 1, (byte)powerMode);
                        return JsonResult(true);
                    case "RGB_ON":
                        SetBytes(103, 0, 0, 0, 243);
                        WriteBytes(2, 34, 0);
                        return JsonResult(true);
                    case "RGB_OFF":
                        SetBytes(103, 1, 0, 0, 243);
                        WriteBytes(2, 34, 1);
                        return JsonResult(true);
                    case "SET_SLEEP_TIMER":
                        var seconds = payload.GetProperty("seconds").GetInt32();
                        SetBytes(103, (byte)(seconds & 0xff), (byte)((seconds >> 8) & 0xff), 0, 246);
                        WriteBytes(2, 36, (byte)(seconds & 0xff), (byte)((seconds >> 8) & 0xff));
                        return JsonResult(true);
                    case "OVERRIDE_BOOT_EFFECT":
                        var suppress = payload.GetProperty("suppress").GetBoolean() ? (byte)1 : (byte)0;
                        SetBytes(103, suppress, 0, 0, 247);
                        WriteBytes(2, 37, suppress);
                        return JsonResult(true);
                    case "SET_CAMERA":
                        var cameraEnabled = payload.GetProperty("enabled").GetBoolean() ? (byte)1 : (byte)0;
                        WriteBytes(1, 6, cameraEnabled);
                        SetBytes(34, cameraEnabled, 0, 0, 0);
                        return JsonResult(true, new Dictionary<string, object> { ["enabled"] = cameraEnabled != 0 });
                    case "SET_WIN_KEY_LOCK":
                        return SetKeyboardOption(winKeyLocked: payload.GetProperty("locked").GetBoolean());
                    case "SET_SWAP_WIN_FN":
                        return SetKeyboardOption(swapWinFn: payload.GetProperty("swapped").GetBoolean());
                    case "SET_FN_KEY_LOCK":
                        return SetKeyboardOption(fnKeyLocked: payload.GetProperty("locked").GetBoolean());
                    case "SET_AIRPLANE":
                        var airplaneEnabled = payload.GetProperty("enabled").GetBoolean();
                        var apByte = (byte)(airplaneEnabled ? 1 : 0);
                        SetBytes(121, apByte, 0, 0, 0x1A);
                        SetBytes(109, 0, 0, 0, 0);
                        SetBytes(19, 1, 0, 0, 0);
                        SetBytes(121, apByte, 0, 0, 0x1A);
                        return JsonResult(true, new Dictionary<string, object> { ["enabled"] = airplaneEnabled });
                    case "SET_BLUE_LIGHT":
                        var blueLightLevel = (byte)Math.Clamp(payload.GetProperty("level").GetInt32(), 0, 10);
                        WriteBytes(1, 34, blueLightLevel);
                        return JsonResult(true, new Dictionary<string, object> { ["level"] = (int)blueLightLevel });
                    case "GET_FAN_STATUS":
                        var buffer = new byte[256];
                        GetDCHUDataBufferNative(12, buffer);
                        var fanData = new Dictionary<string, object>
                        {
                            ["CPU_FAN_rpm"] = DecodeRpm(buffer[2], buffer[3]),
                            ["GPU_FAN_rpm"] = DecodeRpm(buffer[4], buffer[5]),
                            ["cpu_temp"] = NormalizeTemp(buffer[18]),
                            ["gpu_temp"] = NormalizeTemp(buffer[19], buffer[20])
                        };
                        return JsonResult(true, fanData);
                    case "SET_BATTERY_CHARGE_LIMIT":
                        var lower = payload.GetProperty("lower").GetInt32();
                        var upper = payload.GetProperty("upper").GetInt32();
                        var maxMode = lower == 95 && upper == 100;
                        var batteryBuffer = new byte[256];
                        batteryBuffer[0] = 0x1F;
                        batteryBuffer[1] = (byte)(maxMode ? 0 : 1);
                        batteryBuffer[2] = (byte)lower;
                        batteryBuffer[3] = (byte)upper;
                        var outputA = new byte[256];
                        var outputB = new byte[256];
                        var outputLength = 0;
                        var outputStatus = 0;
                        var batteryResult = SetDCHUDataExNative(
                            4,
                            batteryBuffer,
                            batteryBuffer.Length,
                            outputA,
                            outputB,
                            outputA.Length,
                            ref outputLength,
                            ref outputStatus);
                        if (batteryResult < 0)
                            return JsonResult(false, null, $"Battery limiter command failed ({batteryResult})");
                        if (!maxMode)
                            WriteBytes(1, 46, 1);
                        return JsonResult(true, new Dictionary<string, object>
                        {
                            ["lower"] = lower,
                            ["upper"] = upper,
                            ["mode"] = maxMode ? "max" : "custom",
                            ["result"] = batteryResult
                        });
                    case "GET_BATTERY_CHARGE_LIMIT":
                        var batteryBufferRead = new byte[256];
                        GetDCHUDataBufferNative(4, batteryBufferRead);
                        var firmwareLimits = DecodeBatteryLimit(batteryBufferRead);
                        if (firmwareLimits != null)
                            return JsonResult(true, firmwareLimits);
                        return JsonResult(true, null);
                    case "UPDATE_IDLE_CFG":
                        return JsonResult(true);
                    case "GET_POWER_MODE":
                        var power = ReadBytes(1, 1, 1);
                        return JsonResult(true, new Dictionary<string, object> { ["mode"] = power.Length > 0 ? power[0] : 2 });
                    case "GET_RGB":
                        var currentRgb = ReadBytes(2, 81, 3);
                        return JsonResult(true, new Dictionary<string, object>
                        {
                            ["r"] = (int)currentRgb[0],
                            ["g"] = (int)currentRgb[1],
                            ["b"] = (int)currentRgb[2]
                        });
                    case "GET_STATUS":
                        var settingsPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "ControlCenter", "settings.json");
                        var statusState = new Dictionary<string, object?>();
                        if (File.Exists(settingsPath))
                        {
                            var savedState = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>(File.ReadAllText(settingsPath));
                            if (savedState != null)
                            {
                                foreach (var item in savedState)
                                    statusState[item.Key] = item.Value.Clone();
                            }
                        }

                        var rgb = ReadBytes(2, 81, 3);
                        statusState["rgb_r"] = (int)rgb[0];
                        statusState["rgb_g"] = (int)rgb[1];
                        statusState["rgb_b"] = (int)rgb[2];
                        statusState["brightness"] = (int)ReadBytes(2, 35, 1)[0];
                        statusState["rgb_on"] = ReadBytes(2, 34, 1)[0] == 0;
                        statusState["fan_mode"] = (int)ReadBytes(4, 5, 1)[0];
                        statusState["fan_offset"] = (int)ReadBytes(4, 7, 1)[0];
                        statusState["power_mode"] = (int)ReadBytes(1, 1, 1)[0];
                        statusState["camera_enabled"] = ReadBytes(1, 6, 1)[0] != 0;
                        var keyOptions = ReadBytes(1, 36, 3);
                        statusState["fn_key_locked"] = keyOptions[0] == 1;
                        statusState["win_key_locked"] = keyOptions[1] == 2;
                        statusState["swap_win_fn"] = keyOptions[2] == 1;
                        if (GetDCHUDataIntegerNative(70, out var airplaneState) >= 0)
                            statusState["airplane_mode"] = (airplaneState & 1) != 0;
                        statusState["blue_light_filter"] = Math.Clamp((int)ReadBytes(1, 34, 1)[0], 0, 10);
                        return JsonResult(true, new Dictionary<string, object> { ["state"] = statusState });
                    default:
                        return JsonResult(false, null, $"Unsupported native command: {cmd}");
                }
            }
            catch (Exception ex)
            {
                LastError = ex.Message;
                WriteIpcLog("SEND_NATIVE_ERROR", ex.Message);
                return JsonResult(false, null, ex.Message);
            }
        }
    }

    private static JsonElement? SetKeyboardOption(
        bool? fnKeyLocked = null,
        bool? winKeyLocked = null,
        bool? swapWinFn = null)
    {
        var keyStates = ReadBytes(1, 36, 3);
        var fnLockByte = fnKeyLocked.HasValue
            ? (byte)(fnKeyLocked.Value ? 1 : 2)
            : (keyStates[0] is 1 or 2 ? keyStates[0] : (byte)2);
        var winByte = winKeyLocked.HasValue
            ? (byte)(winKeyLocked.Value ? 2 : 1)
            : (keyStates[1] is 1 or 2 ? keyStates[1] : (byte)1);
        var swapByte = swapWinFn.HasValue
            ? (byte)(swapWinFn.Value ? 1 : 2)
            : (keyStates[2] is 1 or 2 ? keyStates[2] : (byte)2);

        var keyBuffer = new byte[256];
        keyBuffer[0] = 0x19;
        keyBuffer[1] = fnLockByte;
        keyBuffer[2] = winByte;
        keyBuffer[3] = swapByte;
        var keyOutA = new byte[256];
        var keyOutB = new byte[256];
        var keyOutLen = 0;
        var keyOutStatus = 0;
        var keyRes = SetDCHUDataExNative(
            4,
            keyBuffer,
            keyBuffer.Length,
            keyOutA,
            keyOutB,
            keyOutA.Length,
            ref keyOutLen,
            ref keyOutStatus);
        if (keyRes < 0)
            return JsonResult(false, null, $"Keyboard option command failed ({keyRes})");

        WriteBytes(1, 36, fnLockByte, winByte, swapByte);
        return JsonResult(true, new Dictionary<string, object>
        {
            ["fn_key_locked"] = fnLockByte == 1,
            ["win_key_locked"] = winByte == 2,
            ["swap_win_fn"] = swapByte == 1
        });
    }

    private static JsonElement? JsonResult(bool ok, object? data = null, string? error = null)
    {
        var value = new Dictionary<string, object?> { ["ok"] = ok };
        if (data != null) value["data"] = data;
        if (error != null) value["error"] = error;
        return JsonSerializer.SerializeToElement(value).Clone();
    }

    private static Dictionary<string, object>? DecodeBatteryLimit(byte[] payload)
    {
        for (var index = 0; index + 3 < payload.Length; index++)
        {
            if (payload[index] != 0x1F)
                continue;

            var flag = payload[index + 1];
            var lower = payload[index + 2];
            var upper = payload[index + 3];
            if (flag == 0)
                return new Dictionary<string, object>
                {
                    ["lower"] = 95,
                    ["upper"] = 100,
                    ["mode"] = "max",
                    ["enabled"] = true,
                    ["source"] = "firmware"
                };
            if (flag == 1 && lower < upper && upper <= 100)
                return new Dictionary<string, object>
                {
                    ["lower"] = lower,
                    ["upper"] = upper,
                    ["mode"] = lower == 70 && upper == 80 ? "recommended" : "custom",
                    ["enabled"] = true,
                    ["source"] = "firmware"
                };
        }

        return null;
    }

    private static int DecodeRpm(byte hi, byte lo)
    {
        var raw = lo + (hi << 8);
        return raw == 0 ? 0 : (int)Math.Round(60.0 / (5.56521739130435e-05 * raw) * 2.0);
    }

    private static int NormalizeTemp(params byte[] values)
    {
        foreach (var value in values)
            if (value is >= 1 and <= 110) return value;
        return 0;
    }

    private static void WriteIpcLog(string direction, string text)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(IpcLogPath)!);
            File.AppendAllText(IpcLogPath,
                $"{DateTime.Now:O} [{direction}] {text}{Environment.NewLine}");
        }
        catch
        {
        }
    }

    public void Dispose()
    {
    }
}
