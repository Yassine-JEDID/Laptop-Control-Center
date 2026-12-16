using System.IO;
using System.Globalization;
using System.Net.Http;
using System.Reflection;
using System.Text.Json;
using Microsoft.Win32;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shell;
using System.Windows.Threading;
using System.Runtime.InteropServices;

namespace ControlCenter.App;

public partial class MainWindow : Window
{
    private readonly HardwarePipeClient _pipe = new();
    private readonly DispatcherTimer _connectionTimer;
    private readonly DispatcherTimer _rgbSyncTimer;
    private readonly DispatcherTimer _effectTimer;
    private readonly DispatcherTimer _saveTimer;
    private readonly DispatcherTimer _systemTelemetryTimer;
    private readonly DispatcherTimer _batteryApplyTimer;
    private static readonly HttpClient UpdateHttpClient = CreateUpdateHttpClient();
    private const string StartupRegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string StartupRegistryValue = "LaptopControlCenter";
    private const string UpdateVersionUrl = "https://drive.google.com/uc?export=download&id=187PQpM1zk9mEWzYC8XH06qGKGQ3CbSok&confirm=1";
    private const string UpdateInstallerUrl = "https://drive.google.com/uc?export=download&id=16QQaARDZ23LxL8a6VFBnWyuQ9ge0V8qH&confirm=1";
    private AppState _state;
    private string _activeEffect = "static";
    private double _effectPhase;
    private double _breathingLevel = 1;
    private bool _syncingHardwareState;
    private bool _draggingColorWheel;
    private bool _rgbPollInProgress;
    private bool _systemTelemetryPollInProgress;
    private bool _draggingBatteryRange;
    private bool _draggingBatteryLower;
    private bool _syncingSettingsControls;
    private bool _syncingBatteryLimits;
    private bool _batteryLimitsDirty;
    private bool _batteryApplyInProgress;
    private bool _isFullScreen;
    private Rect _windowedBounds;
    private WindowState _windowedState;
    private ResizeMode _windowedResizeMode;
    private double _windowedCaptionHeight;
    private readonly Random _effectRandom = new();
    private System.Windows.Forms.NotifyIcon? _trayIcon;
    private System.Drawing.Icon? _trayAppIcon;

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hwnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hwnd, IntPtr hdc);

    [DllImport("gdi32.dll")]
    private static extern uint GetPixel(IntPtr hdc, int x, int y);

    [DllImport("user32.dll")]
    private static extern int GetSystemMetrics(int index);

    [DllImport("user32.dll")]
    private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);

    public MainWindow()
    {
        try
        {
            var marker = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "ControlCenter", "main-window.log");
            Directory.CreateDirectory(Path.GetDirectoryName(marker)!);
            File.AppendAllText(marker, $"{DateTime.Now:O} MainWindow starting{Environment.NewLine}");
        }

        catch
        {
        }

        try
        {
            InitializeComponent();
            LoadApplicationIcon();
            InitializeColorWheel();
            _state = AppStateStore.Load();
            SystemEvents.UserPreferenceChanged += SystemThemePreferenceChanged;

        _connectionTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        _connectionTimer.Tick += (_, _) => _ = PollStatusAsync();
        _rgbSyncTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(100) };
        _rgbSyncTimer.Tick += (_, _) => _ = PollRgbStatusAsync();
        _effectTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
        _effectTimer.Tick += (_, _) => RenderEffect();
        _saveTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
        _saveTimer.Tick += (_, _) =>
        {
            _saveTimer.Stop();
            AppStateStore.SaveLastState(_state);
            AppStateStore.UpdateSettings(_state);
        };
        _systemTelemetryTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _systemTelemetryTimer.Tick += (_, _) => _ = PollSystemTelemetryAsync();
        _batteryApplyTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        _batteryApplyTimer.Tick += (_, _) =>
        {
            _batteryApplyTimer.Stop();
            ApplyBatteryLimits();
        };

            File.AppendAllText(
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "ControlCenter", "main-window.log"),
                $"{DateTime.Now:O} MainWindow initialized{Environment.NewLine}");

        InitializeTray();
        RefreshProfiles();
        RestoreState();
        RefreshFavoriteColors();
        SelectKeyboard();
        _ = InitializeHardwareAsync();
        }
        catch (Exception ex)
        {
            var marker = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "ControlCenter", "main-window.log");
            Directory.CreateDirectory(Path.GetDirectoryName(marker)!);
            File.AppendAllText(marker, $"{DateTime.Now:O} MainWindow exception: {ex}{Environment.NewLine}");
            throw;
        }
    }

    private void RestoreState()
    {
        ThemeCombo.SelectedValue = _state.ThemeMode;
        var startOnBoot = IsStartOnBootEnabled();
        _state = _state with { StartOnBoot = startOnBoot };
        _syncingSettingsControls = true;
        StartOnBootCheck.IsChecked = startOnBoot;
        TouchpadCheck.IsChecked = _state.TouchpadEnabled;
        _syncingSettingsControls = false;
        AppVersionText.Text = $"Version {GetApplicationVersion()}";
        ApplyTheme();

        RedSlider.Value = _state.R;
        GreenSlider.Value = _state.G;
        BlueSlider.Value = _state.B;
        BrightnessSlider.Value = _state.Brightness;
        SpeedSlider.Value = Math.Clamp(_state.Speed, 0.1, 3.0);
        FanOffsetSlider.Value = Math.Clamp(_state.FanOffset, 0, 50);
        IdleRgbCheck.IsChecked = _state.IdleRgbEnabled;
        BatterySaveCheck.IsChecked = _state.BatteryPowerSave;
        IdleT1Slider.Value = _state.IdleT1;
        IdleT2Slider.Value = _state.IdleT2;
        BootEffectCheck.IsChecked = _state.BootEffectEnabled;
        SleepTimerSlider.Value = _state.SleepTimer;
        UpdateColorWheelCursor(_state.R, _state.G, _state.B);
        UpdateCurrentColorHex();
        UpdateBrightnessCursor();
        BrightnessText.Text = _state.Brightness.ToString();
        SpeedText.Text = $"{_state.Speed / 1.5:0.0}×";
        FanOffsetText.Text = $"+{_state.FanOffset}%";
        SleepTimerText.Text = _state.SleepTimer == 0 ? "Off" : $"{_state.SleepTimer}s";

        if (_state.Effect == "breathing")
            StartBreathing();
        else if (_state.Effect is "wave_rgb" or "fire" or "ocean" or "random_flash")
            StartEffect(_state.Effect);
        else if (_state.Effect is "screen_sync" or "screen_sweep")
            StartScreenEffect(_state.Effect);
        else
            _activeEffect = "static";

        UpdateEffectSelection();
        UpdateFanModeSelection(_state.FanMode);
        UpdatePowerModeSelection(_state.PowerMode);
        UpdateRgbPowerSelection(_state.RgbEnabled);
        UpdateBreathingIntensityCursor();
    }

    private void LoadApplicationIcon()
    {
        var iconPath = Path.Combine(AppContext.BaseDirectory, "rgboff.ico");
        if (!File.Exists(iconPath)) return;

        var icon = new BitmapImage();
        icon.BeginInit();
        icon.UriSource = new Uri(iconPath, UriKind.Absolute);
        icon.CacheOption = BitmapCacheOption.OnLoad;
        icon.EndInit();
        Icon = icon;
    }

    private async Task InitializeHardwareAsync()
    {
        await ApplyRestoredHardwareStateAsync();
        _rgbSyncTimer.Start();
        _connectionTimer.Start();
        _systemTelemetryTimer.Start();
        _ = PollSystemTelemetryAsync();
        await PollStatusAsync();
    }

    private async Task ApplyRestoredHardwareStateAsync()
    {
        await Task.Run(() =>
        {
            var r = _state.R;
            var g = _state.G;
            var b = _state.B;
            _pipe.Send(_state.RgbEnabled
                ? new { cmd = "SET_RGB", r, g, b }
                : new { cmd = "RGB_OFF" });
            _pipe.Send(new { cmd = "SET_BRIGHTNESS", value = _state.Brightness });
            _pipe.Send(new { cmd = "SET_FAN", mode = _state.FanMode });
            _pipe.Send(new { cmd = "SET_FAN_OFFSET", offset = _state.FanOffset });
            _pipe.Send(new { cmd = "SET_POWER", mode = _state.PowerMode });
            _pipe.Send(new { cmd = "OVERRIDE_BOOT_EFFECT", suppress = !_state.BootEffectEnabled });
            _pipe.Send(new { cmd = "SET_SLEEP_TIMER", seconds = _state.SleepTimer });

            var cfg = new Dictionary<string, object>
            {
                ["idle_rgb_enabled"] = _state.IdleRgbEnabled,
                ["idle_t1"] = _state.IdleT1,
                ["idle_t2"] = _state.IdleT2,
                ["battery_powersave"] = _state.BatteryPowerSave
            };
            _pipe.Send(new { cmd = "UPDATE_IDLE_CFG", cfg });
        });
    }

    private async Task PollStatusAsync()
    {
        await Task.Run(() =>
        {
            var ping = _pipe.Send(new { cmd = "PING" });
            var status = _pipe.Send(new { cmd = "GET_STATUS" });
            var fan = _pipe.Send(new { cmd = "GET_FAN_STATUS" });
            var power = _pipe.Send(new { cmd = "GET_POWER_MODE" });
            var battery = _pipe.Send(new { cmd = "GET_BATTERY_CHARGE_LIMIT" });
            Dispatcher.BeginInvoke(() => ReadStatus(ping, status, fan, power, battery));
        });
    }

    private async Task PollRgbStatusAsync()
    {
        if (_rgbPollInProgress || _activeEffect != "static" || IsRgbControlActive()) return;

        _rgbPollInProgress = true;
        try
        {
            var rgb = await Task.Run(() => _pipe.Send(new { cmd = "GET_RGB" }));
            if (rgb is not JsonElement response ||
                !response.TryGetProperty("data", out var data) ||
                IsRgbControlActive() ||
                _activeEffect != "static")
                return;

            var red = Math.Clamp(ReadInt(data, "r", _state.R), 0, 255);
            var green = Math.Clamp(ReadInt(data, "g", _state.G), 0, 255);
            var blue = Math.Clamp(ReadInt(data, "b", _state.B), 0, 255);
            SyncRgbColor((byte)red, (byte)green, (byte)blue);
        }
        finally
        {
            _rgbPollInProgress = false;
        }
    }

    private async Task PollSystemTelemetryAsync()
    {
        if (_systemTelemetryPollInProgress) return;

        _systemTelemetryPollInProgress = true;
        try
        {
            var snapshot = await Task.Run(() => new
            {
                CpuName = SystemTelemetry.ReadCpuName(),
                CpuFrequency = SystemTelemetry.ReadCpuFrequencyMHz(),
                CpuUsage = SystemTelemetry.ReadCpuUsagePercent(),
                Ram = SystemTelemetry.ReadMemoryUsage(),
                Gpu = SystemTelemetry.ReadGpu(),
                Battery = SystemTelemetry.ReadBattery()
            });
            ReadSystemTelemetry(
                snapshot.CpuName,
                snapshot.CpuFrequency,
                snapshot.CpuUsage,
                snapshot.Ram,
                snapshot.Gpu,
                snapshot.Battery);
        }
        finally
        {
            _systemTelemetryPollInProgress = false;
        }
    }

    private void ReadSystemTelemetry(
        string cpuName,
        uint? cpuFrequencyMHz,
        double? cpuUsage,
        MemoryTelemetry? ram,
        GpuTelemetry? gpu,
        BatteryTelemetry? battery)
    {
        CpuNameText.Text = cpuName;
        CpuNameText.ToolTip = cpuName;
        CpuFrequencyText.Text = FormatFrequency(cpuFrequencyMHz);
        CpuUsageText.Text = FormatPercent(cpuUsage);
        CpuUsageBar.Value = cpuUsage ?? 0;
        RamUsageText.Text = FormatMemory(ram);
        RamUsageBar.Value = ram?.UsagePercent ?? 0;

        GpuNameText.Text = gpu?.Name ?? "GPU telemetry unavailable";
        GpuNameText.ToolTip = GpuNameText.Text;
        GpuFrequencyText.Text = FormatFrequency(gpu?.FrequencyMHz);
        if (gpu?.UsagePercent is double gpuUsage)
        {
            GpuUsageText.Text = FormatPercent(gpuUsage);
            GpuUsageBar.Value = gpuUsage;
        }
        else
        {
            GpuUsageText.Text = "--%";
            GpuUsageBar.Value = 0;
        }

        if (gpu?.PowerWatts is double gpuPower)
            GpuPowerText.Text = $"{gpuPower:0.0} W";
        else
            GpuPowerText.Text = "-- W";

        if (gpu?.TemperatureC is int gpuTemperature)
        {
            var text = $"{gpuTemperature}°C";
            CoolingGpuTempText.Text = text;
        }

        VramUsageText.Text = FormatMemory(gpu?.Memory);
        VramUsageBar.Value = gpu?.Memory?.UsagePercent ?? 0;
        UpdateBatteryDisplay(battery);
    }

    private static string FormatPercent(double? value) =>
        value is double percent ? $"{Math.Clamp(percent, 0, 100):0}%" : "--%";

    private static string FormatFrequency(uint? value) =>
        value is uint frequency ? $"{frequency:N0} MHz" : "-- MHz";

    private static string FormatMemory(MemoryTelemetry? memory) =>
        memory is not null
            ? $"{memory.UsagePercent:0}%  ·  {ToGigabytes(memory.UsedBytes):0.0} / {ToGigabytes(memory.TotalBytes):0.0} GB"
            : "--%  ·  -- / -- GB";

    private static double ToGigabytes(ulong bytes) => bytes / 1_073_741_824.0;

    private void UpdateBatteryDisplay(BatteryTelemetry? battery)
    {
        if (battery is null)
        {
            BatteryPercentText.Text = "--%";
            BatteryStatusText.Text = "Battery status unavailable";
            BatteryFill.Height = 0;
            BatteryCurrentLine.Visibility = Visibility.Collapsed;
            return;
        }

        if (!battery.HasBattery)
        {
            BatteryPercentText.Text = "--%";
            BatteryStatusText.Text = "No battery detected";
            BatteryFill.Height = 0;
            BatteryCurrentLine.Visibility = Visibility.Collapsed;
            return;
        }

        if (battery.Percent is int percent)
        {
            BatteryPercentText.Text = $"{percent}%";
            var currentY = BatteryLevelCanvas.Height * (1 - percent / 100.0);
            BatteryFill.Height = BatteryLevelCanvas.Height - currentY;
            Canvas.SetTop(BatteryFill, currentY);
            BatteryCurrentLine.Y1 = currentY;
            BatteryCurrentLine.Y2 = currentY;
            Canvas.SetTop(BatteryPercentText, Math.Clamp(currentY + 4, 0, BatteryLevelCanvas.Height - 18));
            BatteryCurrentLine.Visibility = Visibility.Visible;
            BatteryFill.Background = new SolidColorBrush(percent <= 15
                ? System.Windows.Media.Color.FromRgb(248, 113, 113)
                : percent <= 35
                    ? System.Windows.Media.Color.FromRgb(251, 191, 36)
                    : System.Windows.Media.Color.FromRgb(77, 216, 166));
        }
        else
        {
            BatteryPercentText.Text = "--%";
            BatteryFill.Height = 0;
            BatteryCurrentLine.Visibility = Visibility.Collapsed;
        }

        UpdateBatteryLimitMarkers();
        BatteryStatusText.Text = battery.IsCharging
            ? "Charging"
            : battery.OnAc switch
            {
                true => "Plugged in",
                false => "On battery",
                _ => "Power status unavailable"
            };
    }

    private void UpdateBatteryLimitMarkers()
    {
        var lower = (int)Math.Round(BatteryLowerSlider.Value);
        var upper = (int)Math.Round(BatteryUpperSlider.Value);
        var upperY = BatteryLevelCanvas.Height * (1 - upper / 100.0);
        var lowerY = BatteryLevelCanvas.Height * (1 - lower / 100.0);

        BatteryLimitText.Text = $"{lower}% – {upper}%";
        BatteryUpperLimitLine.Y1 = upperY;
        BatteryUpperLimitLine.Y2 = upperY;
        BatteryLowerLimitLine.Y1 = lowerY;
        BatteryLowerLimitLine.Y2 = lowerY;
        BatteryUpperLabel.Text = $"Max {upper}%";
        BatteryLowerLabel.Text = $"Min {lower}%";
        Canvas.SetTop(BatteryUpperLabel, Math.Clamp(upperY - 8, 0, BatteryLevelCanvas.Height - 16));
        Canvas.SetTop(BatteryLowerLabel, Math.Clamp(lowerY - 8, 0, BatteryLevelCanvas.Height - 16));
        UpdateBatteryRangeMarkers();
    }

    private void UpdateBatteryRangeMarkers()
    {
        var left = 8.0;
        var right = BatteryRangeCanvas.ActualWidth - 8;
        if (right <= left)
            return;

        var lower = (int)Math.Round(BatteryLowerSlider.Value);
        var upper = (int)Math.Round(BatteryUpperSlider.Value);
        var lowerX = left + (lower - 20) / 80.0 * (right - left);
        var upperX = left + (upper - 20) / 80.0 * (right - left);

        BatteryRangeTrack.X1 = left;
        BatteryRangeTrack.X2 = right;
        BatteryRangeSelection.X1 = lowerX;
        BatteryRangeSelection.X2 = upperX;
        Canvas.SetLeft(BatteryLowerThumb, lowerX - BatteryLowerThumb.Width / 2);
        Canvas.SetLeft(BatteryUpperThumb, upperX - BatteryUpperThumb.Width / 2);
        Canvas.SetTop(BatteryLowerThumb, (BatteryRangeCanvas.Height - BatteryLowerThumb.Height) / 2);
        Canvas.SetTop(BatteryUpperThumb, (BatteryRangeCanvas.Height - BatteryUpperThumb.Height) / 2);
    }

    private void BatteryRangeCanvas_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (IsLoaded)
            UpdateBatteryRangeMarkers();
    }

    private void BatteryRange_MouseDown(object sender, MouseButtonEventArgs e)
    {
        var point = e.GetPosition(BatteryRangeCanvas);
        var lowerX = Canvas.GetLeft(BatteryLowerThumb) + BatteryLowerThumb.Width / 2;
        var upperX = Canvas.GetLeft(BatteryUpperThumb) + BatteryUpperThumb.Width / 2;
        _draggingBatteryLower = Math.Abs(point.X - lowerX) <= Math.Abs(point.X - upperX);
        _draggingBatteryRange = true;
        BatteryRangeCanvas.CaptureMouse();
        SetBatteryRangeValue(point.X);
        e.Handled = true;
    }

    private void BatteryRange_MouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (_draggingBatteryRange && e.LeftButton == MouseButtonState.Pressed)
            SetBatteryRangeValue(e.GetPosition(BatteryRangeCanvas).X);
    }

    private void BatteryRange_MouseUp(object sender, MouseButtonEventArgs e)
    {
        _draggingBatteryRange = false;
        BatteryRangeCanvas.ReleaseMouseCapture();
    }

    private void SetBatteryRangeValue(double x)
    {
        var left = 8.0;
        var right = BatteryRangeCanvas.ActualWidth - 8;
        if (right <= left)
            return;

        var percentage = 20 + (Math.Clamp(x, left, right) - left) / (right - left) * 80;
        if (_draggingBatteryLower)
        {
            var value = Math.Clamp((int)Math.Round(percentage), 20, 95);
            if (value >= BatteryUpperSlider.Value)
                value = Math.Max(20, (int)Math.Round(BatteryUpperSlider.Value) - 1);
            BatteryLowerSlider.Value = value;
        }
        else
        {
            var value = Math.Clamp((int)Math.Round(percentage), 30, 100);
            if (value <= BatteryLowerSlider.Value)
                value = Math.Min(100, (int)Math.Round(BatteryLowerSlider.Value) + 1);
            BatteryUpperSlider.Value = value;
        }
    }

    private bool IsRgbControlActive() =>
        _draggingColorWheel ||
        RedSlider.IsMouseCaptureWithin ||
        GreenSlider.IsMouseCaptureWithin ||
        BlueSlider.IsMouseCaptureWithin;

    private void SyncRgbColor(byte red, byte green, byte blue)
    {
        var changed = _state.R != red || _state.G != green || _state.B != blue;
        _state = _state with { R = red, G = green, B = blue };
        _syncingHardwareState = true;
        try
        {
            if (!RedSlider.IsMouseCaptureWithin) RedSlider.Value = red;
            if (!GreenSlider.IsMouseCaptureWithin) GreenSlider.Value = green;
            if (!BlueSlider.IsMouseCaptureWithin) BlueSlider.Value = blue;
        }
        finally
        {
            _syncingHardwareState = false;
        }

        UpdateColorDisplay(red, green, blue);
        UpdateCurrentColorHex();
        if (changed) QueueSave();
    }

    private void ReadStatus(JsonElement? ping, JsonElement? status, JsonElement? fan, JsonElement? power, JsonElement? battery)
    {
        if (ping is not null)
            ConnectionStatusPanel.Visibility = Visibility.Collapsed;
        else
        {
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = string.IsNullOrWhiteSpace(_pipe.LastError)
                ? "Service unavailable"
                : $"Unavailable: {_pipe.LastError}";
        }

        if (fan is JsonElement fanJson && fanJson.TryGetProperty("data", out var fanData))
        {
            var cpuTemp = ReadInt(fanData, "cpu_temp", -1);
            var gpuTemp = ReadInt(fanData, "gpu_temp", -1);
            var cpuRpm = ReadInt(fanData, "CPU_FAN_rpm", -1);
            var gpuRpm = ReadInt(fanData, "GPU_FAN_rpm", -1);
            CoolingCpuTempText.Text = IsValidTemperature(cpuTemp) ? $"{cpuTemp}°C" : "--°C";
            if (IsValidTemperature(gpuTemp))
                CoolingGpuTempText.Text = $"{gpuTemp}°C";
            CpuFanSpeedText.Text = cpuRpm >= 0 ? $"{cpuRpm:N0} RPM" : "-- RPM";
            GpuFanSpeedText.Text = gpuRpm >= 0 ? $"{gpuRpm:N0} RPM" : "-- RPM";
        }

        if (power is JsonElement powerJson && powerJson.TryGetProperty("data", out var powerData) && powerData.TryGetProperty("mode", out var mode) && mode.TryGetInt32(out var powerMode))
        {
            string[] labels = ["Quiet", "Power Saving", "Performance", "Entertainment"];
            PowerText.Text = powerMode is >= 0 and < 4 ? labels[powerMode] : "Unknown";
        }

        if (!_batteryLimitsDirty &&
            battery is JsonElement batteryJson &&
            batteryJson.TryGetProperty("data", out var batteryData) &&
            batteryData.ValueKind == JsonValueKind.Object)
        {
            var lower = ReadInt(batteryData, "lower");
            var upper = ReadInt(batteryData, "upper");
            _syncingBatteryLimits = true;
            try
            {
                if (lower > 0) BatteryLowerSlider.Value = lower;
                if (upper > 0) BatteryUpperSlider.Value = upper;
            }
            finally
            {
                _syncingBatteryLimits = false;
            }
            UpdateBatteryLimitMarkers();
        }

        if (status is JsonElement statusJson &&
            statusJson.TryGetProperty("data", out var statusData) &&
            statusData.TryGetProperty("state", out var state) &&
            state.ValueKind == JsonValueKind.Object)
            SyncHardwareState(state);
    }

    private void SyncHardwareState(JsonElement hardwareState)
    {
        var syncedState = _state with
        {
            R = _activeEffect == "static" ? (byte)Math.Clamp(ReadInt(hardwareState, "rgb_r", _state.R), 0, 255) : _state.R,
            G = _activeEffect == "static" ? (byte)Math.Clamp(ReadInt(hardwareState, "rgb_g", _state.G), 0, 255) : _state.G,
            B = _activeEffect == "static" ? (byte)Math.Clamp(ReadInt(hardwareState, "rgb_b", _state.B), 0, 255) : _state.B,
            Brightness = Math.Clamp(ReadInt(hardwareState, "brightness", _state.Brightness), 0, 255),
            FanMode = ReadInt(hardwareState, "fan_mode", _state.FanMode),
            FanOffset = Math.Clamp(ReadInt(hardwareState, "fan_offset", _state.FanOffset), 0, 50),
            PowerMode = ReadInt(hardwareState, "power_mode", _state.PowerMode),
            RgbEnabled = ReadBool(hardwareState, "rgb_on", _state.RgbEnabled)
        };
        var changed = syncedState != _state;
        _state = syncedState;

        _syncingHardwareState = true;
        try
        {
            if (_activeEffect == "static" && !RedSlider.IsMouseCaptureWithin) RedSlider.Value = _state.R;
            if (_activeEffect == "static" && !GreenSlider.IsMouseCaptureWithin) GreenSlider.Value = _state.G;
            if (_activeEffect == "static" && !BlueSlider.IsMouseCaptureWithin) BlueSlider.Value = _state.B;
            if (!BrightnessSlider.IsMouseCaptureWithin) BrightnessSlider.Value = _state.Brightness;
            if (!FanOffsetSlider.IsMouseCaptureWithin) FanOffsetSlider.Value = _state.FanOffset;
        }
        finally
        {
            _syncingHardwareState = false;
        }

        if (_activeEffect == "static")
        {
            UpdateColorDisplay(_state.R, _state.G, _state.B);
            UpdateCurrentColorHex();
        }
        BrightnessText.Text = _state.Brightness.ToString();
        UpdateBrightnessCursor();
        UpdateBreathingIntensityCursor();
        FanOffsetText.Text = $"+{_state.FanOffset}%";
        UpdateFanModeSelection(_state.FanMode);
        UpdatePowerModeSelection(_state.PowerMode);
        UpdateRgbPowerSelection(_state.RgbEnabled);
        if (changed) QueueSave();
    }

    private static int ReadInt(JsonElement data, string name, int fallback = 0)
    {
        return data.TryGetProperty(name, out var value) && value.TryGetInt32(out var result) ? result : fallback;
    }

    private static bool ReadBool(JsonElement data, string name, bool fallback)
    {
        return data.TryGetProperty(name, out var value) &&
               value.ValueKind is JsonValueKind.True or JsonValueKind.False
            ? value.GetBoolean()
            : fallback;
    }

    private static bool IsValidTemperature(int temperature) => temperature is >= 1 and <= 110;

    private void InitializeColorWheel()
    {
        const int size = 200;
        const double center = size / 2.0;
        const double radius = size / 2.0 - 4;
        var pixels = new byte[size * size * 4];

        for (var y = 0; y < size; y++)
        {
            for (var x = 0; x < size; x++)
            {
                var dx = x - center;
                var dy = y - center;
                var distance = Math.Sqrt(dx * dx + dy * dy);
                var index = (y * size + x) * 4;
                if (distance > radius) continue;

                var hue = (Math.Atan2(-dy, dx) * 180 / Math.PI + 360) % 360;
                var color = HsvToColor(hue, distance / radius);
                pixels[index] = color.B;
                pixels[index + 1] = color.G;
                pixels[index + 2] = color.R;
                pixels[index + 3] = 255;
            }
        }

        var bitmap = new WriteableBitmap(size, size, 96, 96, PixelFormats.Bgra32, null);
        bitmap.WritePixels(new Int32Rect(0, 0, size, size), pixels, size * 4, 0);
        ColorWheelImage.Source = bitmap;
    }

    private static System.Windows.Media.Color HsvToColor(double hue, double saturation)
    {
        var chroma = saturation;
        var x = chroma * (1 - Math.Abs(hue / 60 % 2 - 1));
        var (red, green, blue) = hue switch
        {
            < 60 => (chroma, x, 0.0),
            < 120 => (x, chroma, 0.0),
            < 180 => (0.0, chroma, x),
            < 240 => (0.0, x, chroma),
            < 300 => (x, 0.0, chroma),
            _ => (chroma, 0.0, x)
        };
        var match = 1 - chroma;
        return System.Windows.Media.Color.FromRgb(
            (byte)Math.Round((red + match) * 255),
            (byte)Math.Round((green + match) * 255),
            (byte)Math.Round((blue + match) * 255));
    }

    private static (double Hue, double Saturation) RgbToHsv(byte red, byte green, byte blue)
    {
        var r = red / 255.0;
        var g = green / 255.0;
        var b = blue / 255.0;
        var maximum = Math.Max(r, Math.Max(g, b));
        var minimum = Math.Min(r, Math.Min(g, b));
        var delta = maximum - minimum;

        var hue = delta == 0 ? 0
            : maximum == r ? 60 * ((g - b) / delta % 6)
            : maximum == g ? 60 * ((b - r) / delta + 2)
            : 60 * ((r - g) / delta + 4);
        if (hue < 0) hue += 360;
        var saturation = maximum == 0 ? 0 : delta / maximum;
        return (hue, saturation);
    }

    private void UpdateColorWheelCursor(byte red, byte green, byte blue)
    {
        const double center = 100;
        const double radius = 96;
        const double cursorRadius = 7;
        var (hue, saturation) = RgbToHsv(red, green, blue);
        var angle = hue * Math.PI / 180;
        var distance = saturation * radius;
        Canvas.SetLeft(ColorWheelCursor, center + distance * Math.Cos(angle) - cursorRadius);
        Canvas.SetTop(ColorWheelCursor, center - distance * Math.Sin(angle) - cursorRadius);
    }

    private void UpdateColorDisplay(byte red, byte green, byte blue)
    {
        var color = System.Windows.Media.Color.FromRgb(red, green, blue);
        var gradient = new LinearGradientBrush
        {
            StartPoint = new System.Windows.Point(0, 0),
            EndPoint = new System.Windows.Point(0, 1)
        };
        gradient.GradientStops.Add(new GradientStop(color, 0));
        gradient.GradientStops.Add(new GradientStop(Colors.Black, 1));
        IntensityGradient.Background = gradient;
        UpdateColorWheelCursor(red, green, blue);
    }

    private void UpdateCurrentColorHex()
    {
        CurrentColorHexButton.Content = $"#{_state.R:X2}{_state.G:X2}{_state.B:X2}";
    }

    private void RefreshFavoriteColors()
    {
        FavoriteColorsPanel.Children.Clear();
        foreach (var hex in _state.FavoriteColors)
        {
            if (!TryParseColorHex(hex, out var color))
                continue;

            var item = new StackPanel
            {
                Orientation = System.Windows.Controls.Orientation.Horizontal,
                Margin = new Thickness(0, 0, 8, 4)
            };
            var swatch = new System.Windows.Controls.Button
            {
                Width = 22,
                Height = 22,
                Padding = new Thickness(0),
                Margin = new Thickness(0, 0, 3, 0),
                Background = new SolidColorBrush(color),
                BorderBrush = (System.Windows.Media.Brush)FindResource("Border"),
                BorderThickness = new Thickness(1),
                Tag = hex,
                ToolTip = $"Apply {hex}"
            };
            swatch.Click += ApplyFavoriteColor_Click;
            var copy = new System.Windows.Controls.Button
            {
                Content = hex,
                Padding = new Thickness(2, 0, 3, 0),
                Background = System.Windows.Media.Brushes.Transparent,
                Foreground = (System.Windows.Media.Brush)FindResource("Text"),
                BorderThickness = new Thickness(0),
                Tag = hex,
                ToolTip = "Click to copy the hex color"
            };
            copy.Click += CopyFavoriteColorHex_Click;
            item.Children.Add(swatch);
            item.Children.Add(copy);
            FavoriteColorsPanel.Children.Add(item);
        }
    }

    private static bool TryParseColorHex(string hex, out System.Windows.Media.Color color)
    {
        color = Colors.Transparent;
        if (hex.Length != 7 || hex[0] != '#' ||
            !byte.TryParse(hex.AsSpan(1, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var red) ||
            !byte.TryParse(hex.AsSpan(3, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var green) ||
            !byte.TryParse(hex.AsSpan(5, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var blue))
            return false;

        color = System.Windows.Media.Color.FromRgb(red, green, blue);
        return true;
    }

    private void CopyCurrentColorHex_Click(object sender, RoutedEventArgs e) =>
        CopyColorHex($"#{_state.R:X2}{_state.G:X2}{_state.B:X2}");

    private void CopyFavoriteColorHex_Click(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button { Tag: string hex })
            CopyColorHex(hex);
    }

    private void CopyColorHex(string hex)
    {
        try
        {
            System.Windows.Clipboard.SetText(hex);
            KeyboardColorStatusText.Text = $"Copied {hex}";
        }
        catch (ExternalException)
        {
            KeyboardColorStatusText.Text = "Could not copy color; clipboard is unavailable";
        }
    }

    private void AddFavoriteColor_Click(object sender, RoutedEventArgs e)
    {
        var hex = $"#{_state.R:X2}{_state.G:X2}{_state.B:X2}";
        if (_state.FavoriteColors.Contains(hex, StringComparer.OrdinalIgnoreCase))
        {
            KeyboardColorStatusText.Text = $"{hex} is already a favorite";
            return;
        }

        _state = _state with { FavoriteColors = [.. _state.FavoriteColors, hex] };
        RefreshFavoriteColors();
        KeyboardColorStatusText.Text = $"Added {hex} to favorites";
        QueueSave();
    }

    private void ApplyFavoriteColor_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button { Tag: string hex } ||
            !TryParseColorHex(hex, out var color))
            return;

        SetKeyboardColor(color.R, color.G, color.B);
        KeyboardColorStatusText.Text = $"Applied {hex}";
    }

    private void UpdateAccentColor(byte red, byte green, byte blue)
    {
        var color = System.Windows.Media.Color.FromRgb(red, green, blue);
        Resources["Accent"] = new SolidColorBrush(color);
        Resources["AccentText"] = new SolidColorBrush(GetAccentTextColor(color));
        UpdateEffectSelection();
        UpdateFanModeSelection(_state.FanMode);
        UpdatePowerModeSelection(_state.PowerMode);
        UpdateRgbPowerSelection(_state.RgbEnabled);
    }

    private void ApplyTheme()
    {
        var customBackground = System.Windows.Media.Color.FromRgb(
            _state.BackgroundR,
            _state.BackgroundG,
            _state.BackgroundB);
        var light = _state.ThemeMode switch
        {
            "light" => true,
            "dark" => false,
            "custom" => IsLightColor(customBackground),
            _ => IsSystemLightTheme()
        };

        if (_state.ThemeMode == "custom")
        {
            var shade = light ? Colors.Black : Colors.White;
            SetThemeBrush("Bg", customBackground);
            SetThemeBrush("Panel", BlendColor(customBackground, shade, 0.04));
            SetThemeBrush("Card", BlendColor(customBackground, shade, 0.09));
            SetThemeBrush("CardHover", BlendColor(customBackground, shade, 0.15));
            SetThemeBrush("Border", BlendColor(customBackground, shade, 0.22));
        }
        else
        {
            SetThemeBrush("Bg", light ? "#FFFFFF" : "#000000");
            SetThemeBrush("Panel", light ? "#FFFFFF" : "#080808");
            SetThemeBrush("Card", light ? "#F8F9FB" : "#121212");
            SetThemeBrush("CardHover", light ? "#E9EDF3" : "#1C1C1C");
            SetThemeBrush("Border", light ? "#D5DAE2" : "#303030");
        }
        var themeBackground = _state.ThemeMode == "custom"
            ? customBackground
            : light ? Colors.White : Colors.Black;
        SetThemeBrush(
            "ComboBoxOutline",
            IsLightColor(themeBackground)
                ? System.Windows.Media.Color.FromRgb(32, 32, 32)
                : Colors.White);
        SetThemeBrush("Text", light ? "#171A21" : "#F3F4F6");
        SetThemeBrush("TextMuted", light ? "#596273" : "#A1A1AA");
        var accentBlue = light
            ? System.Windows.Media.Color.FromRgb(40, 102, 199)
            : System.Windows.Media.Color.FromRgb(106, 169, 255);
        SetThemeBrush("AccentBlue", accentBlue);
        SetThemeBrush("AccentBlueText", GetAccentTextColor(accentBlue));
        Resources[System.Windows.SystemColors.HighlightBrushKey] = Resources["CardHover"];
        Resources[System.Windows.SystemColors.HighlightTextBrushKey] = Resources["Text"];
        Resources[System.Windows.SystemColors.InactiveSelectionHighlightBrushKey] = Resources["CardHover"];
        Resources[System.Windows.SystemColors.InactiveSelectionHighlightTextBrushKey] = Resources["Text"];
        BackgroundPreview.Background = new SolidColorBrush(customBackground);
        UpdateAccentColor(_state.AccentR, _state.AccentG, _state.AccentB);
    }

    private void SetThemeBrush(string key, string hexColor)
    {
        Resources[key] = new SolidColorBrush((System.Windows.Media.Color)System.Windows.Media.ColorConverter.ConvertFromString(hexColor));
    }

    private void SetThemeBrush(string key, System.Windows.Media.Color color)
    {
        Resources[key] = new SolidColorBrush(color);
    }

    private static System.Windows.Media.Color BlendColor(
        System.Windows.Media.Color baseColor,
        System.Windows.Media.Color overlay,
        double amount) =>
        System.Windows.Media.Color.FromRgb(
            (byte)Math.Round(baseColor.R + (overlay.R - baseColor.R) * amount),
            (byte)Math.Round(baseColor.G + (overlay.G - baseColor.G) * amount),
            (byte)Math.Round(baseColor.B + (overlay.B - baseColor.B) * amount));

    private const double DarkTextLuminanceThreshold = 0.179;

    private static double GetRelativeLuminance(System.Windows.Media.Color color)
    {
        static double Linearize(byte channel)
        {
            var srgb = channel / 255.0;
            return srgb <= 0.04045
                ? srgb / 12.92
                : Math.Pow((srgb + 0.055) / 1.055, 2.4);
        }

        return 0.2126 * Linearize(color.R)
            + 0.7152 * Linearize(color.G)
            + 0.0722 * Linearize(color.B);
    }

    private static bool IsLightColor(System.Windows.Media.Color color) =>
        GetRelativeLuminance(color) > DarkTextLuminanceThreshold;

    private static System.Windows.Media.Color GetAccentTextColor(System.Windows.Media.Color color)
    {
        return IsLightColor(color)
            ? System.Windows.Media.Color.FromRgb(17, 19, 24)
            : Colors.White;
    }

    private static HttpClient CreateUpdateHttpClient()
    {
        var client = new HttpClient { Timeout = TimeSpan.FromSeconds(8) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("Mozilla/5.0");
        return client;
    }

    private static bool IsSystemLightTheme()
    {
        var value = Registry.GetValue(
            @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            "AppsUseLightTheme",
            1);
        return value is not int lightTheme || lightTheme != 0;
    }

    private void ThemeSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!IsLoaded || _syncingSettingsControls || ThemeCombo.SelectedValue is not string theme)
            return;

        if (theme is not ("light" or "dark" or "system" or "custom"))
            return;

        _state = _state with { ThemeMode = theme };
        ApplyTheme();
        QueueSave();
    }

    private void SystemThemePreferenceChanged(object? sender, UserPreferenceChangedEventArgs e)
    {
        if (_state.ThemeMode == "system")
            Dispatcher.BeginInvoke(new Action(ApplyTheme));
    }

    private void UpdateBrightnessCursor()
    {
        const double cursorSize = 16;
        var range = BrightnessSlider.Maximum - BrightnessSlider.Minimum;
        var level = range <= 0 ? 0 : (BrightnessSlider.Value - BrightnessSlider.Minimum) / range;
        Canvas.SetLeft(BrightnessCursor, (36 - cursorSize) / 2);
        Canvas.SetTop(BrightnessCursor, (162 - cursorSize) * (1 - level));
    }

    private void UpdateBreathingIntensityCursor()
    {
        var breathing = _activeEffect == "breathing";
        BreathingIntensityCursor.Visibility = breathing ? Visibility.Visible : Visibility.Collapsed;
        if (!breathing) return;

        const double cursorSize = 12;
        var range = BrightnessSlider.Maximum - BrightnessSlider.Minimum;
        var breathingIntensity = range <= 0
            ? BrightnessSlider.Minimum
            : BrightnessSlider.Minimum +
              (BrightnessSlider.Value - BrightnessSlider.Minimum) * (0.25 + _breathingLevel * 0.75);
        var level = range <= 0 ? 0 : (breathingIntensity - BrightnessSlider.Minimum) / range;
        Canvas.SetLeft(BreathingIntensityCursor, (36 - cursorSize) / 2 + 5);
        Canvas.SetTop(BreathingIntensityCursor, (162 - cursorSize) * (1 - level));
    }

    private void ColorWheel_MouseDown(object sender, MouseButtonEventArgs e)
    {
        _draggingColorWheel = true;
        ColorWheelCanvas.CaptureMouse();
        PickColorFromWheel(e.GetPosition(ColorWheelCanvas));
        e.Handled = true;
    }

    private void ColorWheel_MouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (_draggingColorWheel && e.LeftButton == MouseButtonState.Pressed)
            PickColorFromWheel(e.GetPosition(ColorWheelCanvas));
    }

    private void ColorWheel_MouseUp(object sender, MouseButtonEventArgs e)
    {
        _draggingColorWheel = false;
        ColorWheelCanvas.ReleaseMouseCapture();
    }

    private void PickColorFromWheel(System.Windows.Point point)
    {
        const double center = 100;
        const double radius = 96;
        var dx = point.X - center;
        var dy = point.Y - center;
        var distance = Math.Sqrt(dx * dx + dy * dy);
        if (distance > radius + 8) return;

        var hue = (Math.Atan2(-dy, dx) * 180 / Math.PI + 360) % 360;
        var color = HsvToColor(hue, Math.Min(1, distance / radius));
        var red = color.R;
        var green = color.G;
        var blue = color.B;

        var keepBreathing = _activeEffect == "breathing";
        if (!keepBreathing)
        {
            _effectTimer.Stop();
            _activeEffect = "static";
        }
        UpdateBreathingIntensityCursor();
        _syncingHardwareState = true;
        try
        {
            RedSlider.Value = red;
            GreenSlider.Value = green;
            BlueSlider.Value = blue;
        }
        finally
        {
            _syncingHardwareState = false;
        }

        _state = _state with { R = red, G = green, B = blue, Effect = _activeEffect, RgbEnabled = true };
        UpdateBreathingIntensityCursor();
        UpdateColorDisplay(red, green, blue);
        UpdateRgbPowerSelection(true);
        UpdateEffectSelection();
        QueueSave();
        if (keepBreathing)
            RenderEffect();
        else
            _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r = red, g = green, b = blue }));
    }

    private void UpdateFanModeSelection(int mode) =>
        UpdateModeSelection(mode, FanAutoButton, FanMaximumButton, FanCustomButton);

    private void UpdatePowerModeSelection(int mode) =>
        UpdateModeSelection(mode, PowerQuietButton, PowerSavingButton, PowerPerformanceButton, PowerEntertainmentButton);

    private void UpdateModeSelection(int mode, params System.Windows.Controls.Button[] buttons)
    {
        foreach (var button in buttons)
        {
            var selected = button.Tag is string tag &&
                           int.TryParse(tag, out var buttonMode) &&
                           buttonMode == mode;
            button.Background = (System.Windows.Media.Brush)FindResource(selected ? "Accent" : "CardHover");
            button.Foreground = (System.Windows.Media.Brush)FindResource(selected ? "AccentText" : "Text");
        }
    }

    private void UpdateEffectSelection()
    {
        var buttons = new[]
        {
            ScreenSyncButton, ScreenSweepButton, WaveButton, BreathingButton,
            FireButton, OceanButton, RandomFlashButton, StaticButton
        };
        foreach (var button in buttons)
        {
            var selected = button.Tag is string effect && effect == _activeEffect;
            button.Background = (System.Windows.Media.Brush)FindResource(selected ? "Accent" : "CardHover");
            button.Foreground = (System.Windows.Media.Brush)FindResource(selected ? "AccentText" : "Text");
        }
    }

    private void UpdateRgbPowerSelection(bool enabled)
    {
        RgbToggleButton.Content = enabled ? "Disable RGB" : "Enable RGB";
        RgbToggleButton.Background = (System.Windows.Media.Brush)FindResource(enabled ? "CardHover" : "Accent");
        RgbToggleButton.Foreground = (System.Windows.Media.Brush)FindResource(enabled ? "Text" : "AccentText");
    }

    private void QueueSave()
    {
        _saveTimer.Stop();
        _saveTimer.Start();
    }

    private void RgbSliderChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded || _syncingHardwareState) return;
        SetKeyboardColor(
            (byte)Math.Clamp(RedSlider.Value, 0, 255),
            (byte)Math.Clamp(GreenSlider.Value, 0, 255),
            (byte)Math.Clamp(BlueSlider.Value, 0, 255));
    }

    private void SetKeyboardColor(byte r, byte g, byte b)
    {
        var keepBreathing = _activeEffect == "breathing";
        if (!keepBreathing)
        {
            _effectTimer.Stop();
            _activeEffect = "static";
        }
        _state = _state with { R = r, G = g, B = b, Effect = _activeEffect, RgbEnabled = true };
        _syncingHardwareState = true;
        try
        {
            RedSlider.Value = r;
            GreenSlider.Value = g;
            BlueSlider.Value = b;
        }
        finally
        {
            _syncingHardwareState = false;
        }
        UpdateColorDisplay(r, g, b);
        UpdateCurrentColorHex();
        UpdateBreathingIntensityCursor();
        UpdateEffectSelection();
        UpdateRgbPowerSelection(true);
        QueueSave();
        if (keepBreathing)
            RenderEffect();
        else
            _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r, g, b }));
    }

    private void BrightnessChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded || _syncingHardwareState) return;
        var value = (int)Math.Clamp(BrightnessSlider.Value, 0, 255);
        BrightnessText.Text = value.ToString();
        UpdateBrightnessCursor();
        UpdateBreathingIntensityCursor();
        _state = _state with { Brightness = value };
        QueueSave();
        _ = Task.Run(() => _pipe.Send(new { cmd = "SET_BRIGHTNESS", value }));
    }

    private void SpeedChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        var value = Math.Round(SpeedSlider.Value, 2);
        SpeedText.Text = $"{value / 1.5:0.0}×";
        _state = _state with { Speed = value };
        QueueSave();
    }

    private void Effect_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button { Tag: string effect }) return;
        SelectEffect(effect);
    }

    private void SelectEffect(string effect)
    {
        _effectTimer.Stop();
        _activeEffect = effect;
        _state = _state with { Effect = effect };
        UpdateBreathingIntensityCursor();
        UpdateEffectSelection();
        QueueSave();

        if (effect is "breathing" or "wave_rgb" or "fire" or "ocean" or "random_flash")
            StartEffect(effect);
        else if (effect is "screen_sync" or "screen_sweep")
            StartScreenEffect(effect);
        else if (effect == "static")
        {
            var r = _state.R;
            var g = _state.G;
            var b = _state.B;
            _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r, g, b }));
        }
        else
        {
            ConnectionText.Text = effect == "screen_sweep" ? "Screen Sweep: capture backend pending" : "Screen Sync: capture backend pending";
        }
    }

    private void StartEffect(string effect)
    {
        _activeEffect = effect;
        _effectPhase = 0;
        _effectTimer.Start();
    }

    private void StartScreenEffect(string effect)
    {
        _activeEffect = effect;
        _effectPhase = 0;
        _effectTimer.Start();
        ConnectionText.Text = effect == "screen_sweep" ? "Screen Sweep active" : "Screen Sync active";
    }

    private void StartBreathing()
    {
        _activeEffect = "breathing";
        _effectPhase = 0;
        _breathingLevel = 1;
        UpdateBreathingIntensityCursor();
        _effectTimer.Start();
    }

    private void RenderEffect()
    {
        var effectSpeed = Math.Max(0.1, _state.Speed) / 1.5;
        if (_activeEffect == "breathing")
        {
            _effectPhase += 0.05 * effectSpeed;
            var level = (Math.Sin(_effectPhase) + 1.0) * 0.5;
            _breathingLevel = level;
            UpdateBreathingIntensityCursor();
            PushNativeRgb(
                (byte)(RedSlider.Value * (0.25 + level * 0.75)),
                (byte)(GreenSlider.Value * (0.25 + level * 0.75)),
                (byte)(BlueSlider.Value * (0.25 + level * 0.75)));
        }
        else if (_activeEffect == "wave_rgb")
        {
            _effectPhase += 0.07 * effectSpeed;
            PushNativeRgb(
                (byte)((Math.Sin(_effectPhase) + 1.0) * 127.5),
                (byte)((Math.Sin(_effectPhase + 2.094) + 1.0) * 127.5),
                (byte)((Math.Sin(_effectPhase + 4.189) + 1.0) * 127.5));
        }
        else if (_activeEffect == "fire")
        {
            _effectPhase += 0.08 * effectSpeed;
            var flicker = Math.Sin(_effectPhase);
            PushNativeRgb((byte)(200 + 55 * flicker), (byte)(60 + 40 * flicker), 0);
        }
        else if (_activeEffect == "ocean")
        {
            _effectPhase += 0.06 * effectSpeed;
            PushNativeRgb(0, (byte)(120 + 80 * Math.Sin(_effectPhase)), (byte)(200 + 55 * Math.Sin(_effectPhase * 2)));
        }
        else if (_activeEffect == "random_flash")
        {
            if (_effectPhase <= 0)
                PushNativeRgb((byte)_effectRandom.Next(256), (byte)_effectRandom.Next(256), (byte)_effectRandom.Next(256));
            _effectPhase += 1;
            if (_effectPhase >= 30 / effectSpeed)
                _effectPhase = 0;
        }
        else if (_activeEffect is "screen_sync" or "screen_sweep")
        {
            var rgb = CaptureScreenRgb(_activeEffect == "screen_sweep", _effectPhase);
            _effectPhase += 16 * effectSpeed;
            PushNativeRgb(rgb.R, rgb.G, rgb.B);
        }
    }

    private void PushNativeRgb(byte r, byte g, byte b)
    {
        UpdateColorDisplay(r, g, b);
        _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r, g, b }));
    }

    private (byte R, byte G, byte B) CaptureScreenRgb(bool sweep, double phase)
    {
        var hdc = GetDC(IntPtr.Zero);
        if (hdc == IntPtr.Zero) return (RedSlider.Value == 0 ? (byte)0 : (byte)RedSlider.Value, GreenSlider.Value == 0 ? (byte)0 : (byte)GreenSlider.Value, BlueSlider.Value == 0 ? (byte)0 : (byte)BlueSlider.Value);
        try
        {
            var width = GetSystemMetrics(0);
            var height = GetSystemMetrics(1);
            var x = sweep ? (int)(phase % width) : width / 2;
            var y = sweep ? height / 2 : height / 2;
            var sampleCount = 0;
            var r = 0; var g = 0; var b = 0;
            for (var dx = -40; dx <= 40; dx += 10)
            {
                for (var dy = -40; dy <= 40; dy += 10)
                {
                    var px = Math.Clamp(x + dx, 0, width - 1);
                    var py = Math.Clamp(y + dy, 0, height - 1);
                    var color = GetPixel(hdc, px, py);
                    r += (int)(color & 0xff);
                    g += (int)((color >> 8) & 0xff);
                    b += (int)((color >> 16) & 0xff);
                    sampleCount++;
                }
            }
            return ((byte)(r / sampleCount), (byte)(g / sampleCount), (byte)(b / sampleCount));
        }
        finally { ReleaseDC(IntPtr.Zero, hdc); }
    }

    private void SendHardwareCommand(object command, string successText)
    {
        _ = Task.Run(() =>
        {
            var response = _pipe.Send(command);
            Dispatcher.BeginInvoke(() =>
            {
                if (response is JsonElement result &&
                    result.TryGetProperty("ok", out var ok) &&
                    ok.ValueKind == JsonValueKind.True)
                {
                    ConnectionStatusPanel.Visibility = Visibility.Visible;
                    ConnectionText.Text = successText;
                }
                else
                {
                    ConnectionStatusPanel.Visibility = Visibility.Visible;
                    ConnectionText.Text = string.IsNullOrWhiteSpace(_pipe.LastError)
                        ? "Hardware command failed"
                        : _pipe.LastError;
                }
            });
        });
    }

    private void ApplyCustomFan_Click(object sender, RoutedEventArgs e)
    {
        var points = new object[][]
        {
            new object[] { 40, (int)Math.Round(CustomDuty1.Value) },
            new object[] { 70, (int)Math.Round(CustomDuty2.Value) },
            new object[] { 90, (int)Math.Round(CustomDuty3.Value) }
        };
        SendHardwareCommand(new { cmd = "SET_FAN_CUSTOM", points }, "Custom fan curve applied");
        _state = _state with { FanMode = 6 };
        QueueSave();
    }

    private void FanMode_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button { Tag: string modeText } || !int.TryParse(modeText, out var mode)) return;
        SetFanMode(mode, modeText);
    }

    private void SetFanMode(int mode, string label)
    {
        _state = _state with { FanMode = mode };
        UpdateFanModeSelection(mode);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_FAN", mode }, $"Fan mode {label} applied");
    }

    private void FanOffsetChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded || _syncingHardwareState) return;
        var offset = (int)Math.Round(FanOffsetSlider.Value);
        FanOffsetText.Text = $"+{offset}%";
        _state = _state with { FanOffset = offset };
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_FAN_OFFSET", offset }, $"Fan offset +{offset}% applied");
    }

    private void FanOffsetPreset_Click(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button { Tag: string valueText } && int.TryParse(valueText, out var value))
            FanOffsetSlider.Value = value;
    }

    private void PowerMode_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button { Tag: string modeText } || !int.TryParse(modeText, out var mode)) return;
        SetPowerMode(mode, modeText);
    }

    private void SetPowerMode(int mode, string label)
    {
        _state = _state with { PowerMode = mode };
        UpdatePowerModeSelection(mode);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_POWER", mode }, $"Power mode {label} applied");
    }

    private void ApplyBatteryLimits()
    {
        if (!_batteryLimitsDirty || _batteryApplyInProgress)
            return;

        _batteryApplyInProgress = true;
        var lower = (int)Math.Round(BatteryLowerSlider.Value);
        var upper = (int)Math.Round(BatteryUpperSlider.Value);
        try
        {
            var response = _pipe.Send(new { cmd = "SET_BATTERY_CHARGE_LIMIT", lower, upper });
            var applied = response is JsonElement result &&
                          result.TryGetProperty("ok", out var ok) &&
                          ok.ValueKind == JsonValueKind.True;
            if (applied)
            {
                var limitsMatchCurrentValues =
                    lower == (int)Math.Round(BatteryLowerSlider.Value) &&
                    upper == (int)Math.Round(BatteryUpperSlider.Value);
                if (limitsMatchCurrentValues)
                    _batteryLimitsDirty = false;
                BatteryLimitApplyText.Text = limitsMatchCurrentValues
                    ? $"Applied {lower}%–{upper}%"
                    : "New limits pending; applying in 2 seconds…";
                ConnectionText.Text = $"Battery limits {lower}%–{upper}% applied";
                return;
            }

            var error = response is JsonElement failed &&
                        failed.TryGetProperty("error", out var errorElement) &&
                        errorElement.ValueKind == JsonValueKind.String
                ? errorElement.GetString()
                : _pipe.LastError;
            BatteryLimitApplyText.Text = string.IsNullOrWhiteSpace(error)
                ? "Could not apply battery limits"
                : $"Could not apply: {error}";
        }
        catch (Exception ex) when (ex is DllNotFoundException or EntryPointNotFoundException or
                                   BadImageFormatException or ExternalException or IOException or InvalidOperationException)
        {
            BatteryLimitApplyText.Text = $"Could not apply: {ex.Message}";
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = $"Battery limit command failed: {ex.Message}";
        }
        finally
        {
            _batteryApplyInProgress = false;
            var limitsChangedDuringApply =
                lower != (int)Math.Round(BatteryLowerSlider.Value) ||
                upper != (int)Math.Round(BatteryUpperSlider.Value);
            if (_batteryLimitsDirty && limitsChangedDuringApply && !_batteryApplyTimer.IsEnabled)
                _batteryApplyTimer.Start();
        }
    }

    private void BatteryLimitsChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        UpdateBatteryLimitMarkers();
        if (_syncingBatteryLimits) return;

        _batteryLimitsDirty = true;
        BatteryLimitApplyText.Text = "Applying in 2 seconds…";
        _batteryApplyTimer.Stop();
        _batteryApplyTimer.Start();
    }

    private void SettingsCheckChanged(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded) return;
        _state = _state with
        {
            IdleRgbEnabled = IdleRgbCheck.IsChecked == true,
            BatteryPowerSave = BatterySaveCheck.IsChecked == true,
            BootEffectEnabled = BootEffectCheck.IsChecked == true
        };
        QueueSave();

        if (sender == BootEffectCheck)
        {
            var suppress = !(_state.BootEffectEnabled);
            _ = Task.Run(() => _pipe.Send(new { cmd = "OVERRIDE_BOOT_EFFECT", suppress }));
        }

        if (sender == IdleRgbCheck || sender == BatterySaveCheck)
            SendIdleConfig();
    }

    private void AccentColor_Click(object sender, RoutedEventArgs e)
    {
        using var dialog = new System.Windows.Forms.ColorDialog
        {
            Color = System.Drawing.Color.FromArgb(_state.AccentR, _state.AccentG, _state.AccentB),
            FullOpen = true
        };
        if (dialog.ShowDialog() != System.Windows.Forms.DialogResult.OK)
            return;

        _state = _state with
        {
            AccentR = dialog.Color.R,
            AccentG = dialog.Color.G,
            AccentB = dialog.Color.B
        };
        UpdateAccentColor(_state.AccentR, _state.AccentG, _state.AccentB);
        QueueSave();
    }

    private void BackgroundColor_Click(object sender, RoutedEventArgs e)
    {
        using var dialog = new System.Windows.Forms.ColorDialog
        {
            Color = System.Drawing.Color.FromArgb(_state.BackgroundR, _state.BackgroundG, _state.BackgroundB),
            FullOpen = true
        };
        if (dialog.ShowDialog() != System.Windows.Forms.DialogResult.OK)
            return;

        _state = _state with
        {
            ThemeMode = "custom",
            BackgroundR = dialog.Color.R,
            BackgroundG = dialog.Color.G,
            BackgroundB = dialog.Color.B
        };
        _syncingSettingsControls = true;
        ThemeCombo.SelectedValue = "custom";
        _syncingSettingsControls = false;
        ApplyTheme();
        QueueSave();
    }

    private void StartOnBootChanged(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded || _syncingSettingsControls)
            return;

        var enabled = StartOnBootCheck.IsChecked == true;
        try
        {
            SetStartOnBootEnabled(enabled);
            _state = _state with { StartOnBoot = enabled };
            QueueSave();
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException or System.Security.SecurityException)
        {
            _syncingSettingsControls = true;
            StartOnBootCheck.IsChecked = _state.StartOnBoot;
            _syncingSettingsControls = false;
            System.Windows.MessageBox.Show(this, $"Could not update the startup setting: {ex.Message}", "Startup setting failed", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private static bool IsStartOnBootEnabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(StartupRegistryPath, writable: false);
        return key?.GetValue(StartupRegistryValue) is string;
    }

    private static void SetStartOnBootEnabled(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(StartupRegistryPath, writable: true)
            ?? throw new IOException("Could not open the current user's startup registry key.");

        if (enabled)
        {
            var appHostPath = Path.Combine(AppContext.BaseDirectory, "ControlCenter.App.exe");
            var command = File.Exists(appHostPath)
                ? $"\"{appHostPath}\""
                : $"\"{Environment.ProcessPath ?? "dotnet"}\" \"{Assembly.GetExecutingAssembly().Location}\"";
            key.SetValue(StartupRegistryValue, command, RegistryValueKind.String);
        }
        else
        {
            key.DeleteValue(StartupRegistryValue, throwOnMissingValue: false);
        }
    }

    private void IdleSettingsChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        _state = _state with
        {
            IdleT1 = (int)Math.Round(IdleT1Slider.Value),
            IdleT2 = (int)Math.Round(IdleT2Slider.Value)
        };
        QueueSave();
        SendIdleConfig();
    }

    private void SendIdleConfig()
    {
        var cfg = new Dictionary<string, object>
        {
            ["idle_rgb_enabled"] = _state.IdleRgbEnabled,
            ["idle_t1"] = _state.IdleT1,
            ["idle_t2"] = _state.IdleT2,
            ["battery_powersave"] = _state.BatteryPowerSave
        };
        _ = Task.Run(() => _pipe.Send(new { cmd = "UPDATE_IDLE_CFG", cfg }));
    }

    private void SleepTimerChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        var seconds = (int)Math.Round(SleepTimerSlider.Value / 10.0) * 10;
        SleepTimerText.Text = seconds == 0 ? "Off" : $"{seconds}s";
        _state = _state with { SleepTimer = seconds };
        QueueSave();
        _ = Task.Run(() => _pipe.Send(new { cmd = "SET_SLEEP_TIMER", seconds }));
    }

    private void InitializeTray()
    {
        var iconPath = Path.Combine(AppContext.BaseDirectory, "rgboff.ico");
        _trayAppIcon = File.Exists(iconPath)
            ? new System.Drawing.Icon(iconPath)
            : (System.Drawing.Icon)System.Drawing.SystemIcons.Application.Clone();
        _trayIcon = new System.Windows.Forms.NotifyIcon
        {
            Visible = true,
            Text = "Control Center",
            Icon = _trayAppIcon
        };
        _trayIcon.DoubleClick += (_, _) =>
        {
            Show();
            WindowState = WindowState.Normal;
            Activate();
        };
        var menu = new System.Windows.Forms.ContextMenuStrip();
        void OpenWindow()
        {
            Show();
            WindowState = WindowState.Normal;
            Activate();
        }

        menu.Items.Add("Open", null, (_, _) =>
            Dispatcher.BeginInvoke(OpenWindow));

        var powerMenu = new System.Windows.Forms.ToolStripMenuItem("Power mode");
        foreach (var (label, mode) in new[]
                 {
                     ("Quiet", 0), ("Power Saving", 1), ("Performance", 2), ("Entertainment", 3)
                 })
            powerMenu.DropDownItems.Add(label, null, (_, _) =>
                Dispatcher.BeginInvoke(() => SetPowerMode(mode, label)));
        menu.Items.Add(powerMenu);

        var keyboardMenu = new System.Windows.Forms.ToolStripMenuItem("Keyboard effects");
        foreach (var (label, effect) in new[]
                 {
                     ("Static", "static"), ("Breathing", "breathing"), ("Wave", "wave_rgb"),
                     ("Fire", "fire"), ("Ocean", "ocean"), ("Random flash", "random_flash"),
                     ("Screen sync", "screen_sync"), ("Screen sweep", "screen_sweep")
                 })
            keyboardMenu.DropDownItems.Add(label, null, (_, _) =>
                Dispatcher.BeginInvoke(() => SelectEffect(effect)));
        menu.Items.Add(keyboardMenu);

        var fanMenu = new System.Windows.Forms.ToolStripMenuItem("Fan");
        fanMenu.DropDownItems.Add("Automatic", null, (_, _) =>
            Dispatcher.BeginInvoke(() => SetFanMode(0, "Automatic")));
        fanMenu.DropDownItems.Add("Maximum", null, (_, _) =>
            Dispatcher.BeginInvoke(() => SetFanMode(1, "Maximum")));
        var offsetMenu = new System.Windows.Forms.ToolStripMenuItem("Offset");
        foreach (var offset in new[] { 0, 25, 50 })
            offsetMenu.DropDownItems.Add($"{offset}%", null, (_, _) =>
                Dispatcher.BeginInvoke(() => FanOffsetSlider.Value = offset));
        fanMenu.DropDownItems.Add(offsetMenu);
        menu.Items.Add(fanMenu);
        menu.Items.Add("Exit", null, (_, _) => Close());
        _trayIcon.ContextMenuStrip = menu;
    }

    private void TouchpadChanged(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded) return;
        var enabled = TouchpadCheck.IsChecked == true;
        if (_state.TouchpadEnabled == enabled) return;

        keybd_event(17, 0, 0, UIntPtr.Zero);
        keybd_event(91, 0, 0, UIntPtr.Zero);
        keybd_event(135, 0, 0, UIntPtr.Zero);
        keybd_event(17, 0, 2, UIntPtr.Zero);
        keybd_event(91, 0, 2, UIntPtr.Zero);
        keybd_event(135, 0, 2, UIntPtr.Zero);
        _state = _state with { TouchpadEnabled = enabled };
        QueueSave();
    }

    private async void CheckUpdates_Click(object sender, RoutedEventArgs e)
    {
        var updateButton = sender as System.Windows.Controls.Button;
        if (updateButton is not null)
            updateButton.IsEnabled = false;

        try
        {
            var versionText = await UpdateHttpClient.GetStringAsync(UpdateVersionUrl);
            if (versionText.TrimStart().StartsWith('<'))
                throw new InvalidDataException("The update service returned a web page instead of a version number.");
            if (!double.TryParse(versionText.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out var latestVersion))
                throw new InvalidDataException("The update service returned an invalid version number.");

            var currentVersion = double.Parse(GetApplicationVersion(), CultureInfo.InvariantCulture);
            if (latestVersion <= currentVersion)
            {
                System.Windows.MessageBox.Show(this, $"You are up to date (version {GetApplicationVersion()}).", "Updates", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }

            var update = System.Windows.MessageBox.Show(
                this,
                $"Version {latestVersion.ToString("0.##", CultureInfo.InvariantCulture)} is available. Open the installer download?",
                "Update available",
                MessageBoxButton.YesNo,
                MessageBoxImage.Information);
            if (update == MessageBoxResult.Yes)
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                {
                    FileName = UpdateInstallerUrl,
                    UseShellExecute = true
                });
            }
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or InvalidDataException or FormatException or System.ComponentModel.Win32Exception)
        {
            System.Windows.MessageBox.Show(this, $"Could not check for updates: {ex.Message}", "Update check failed", MessageBoxButton.OK, MessageBoxImage.Error);
        }
        finally
        {
            if (updateButton is not null)
                updateButton.IsEnabled = true;
        }
    }

    private static string GetApplicationVersion() =>
        Assembly.GetExecutingAssembly().GetName().Version?.ToString(2) ?? "Unknown";

    private void RefreshProfiles()
    {
        ProfileCombo.ItemsSource = AppStateStore.LoadProfiles().Keys.ToArray();
    }

    private void SaveProfile_Click(object sender, RoutedEventArgs e)
    {
        var name = ProfileNameBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(name) || name == "Profile name") return;
        var profiles = AppStateStore.LoadProfiles();
        profiles[name] = JsonSerializer.SerializeToElement(new Dictionary<string, object>
        {
            ["r"] = _state.R,
            ["g"] = _state.G,
            ["b"] = _state.B,
            ["brightness"] = _state.Brightness,
            ["effect"] = _activeEffect,
            ["speed"] = _state.Speed
        });
        AppStateStore.SaveProfiles(profiles);
        RefreshProfiles();
        ProfileCombo.SelectedItem = name;
    }

    private void LoadProfileChanged(object sender, System.Windows.Controls.SelectionChangedEventArgs e)
    {
        if (ProfileCombo.SelectedItem is not string name) return;
        var profiles = AppStateStore.LoadProfiles();
        if (!profiles.TryGetValue(name, out var profile)) return;
        RedSlider.Value = profile.ValueKind == JsonValueKind.Object && profile.TryGetProperty("r", out var r) ? r.GetInt32() : RedSlider.Value;
        GreenSlider.Value = profile.ValueKind == JsonValueKind.Object && profile.TryGetProperty("g", out var g) ? g.GetInt32() : GreenSlider.Value;
        BlueSlider.Value = profile.ValueKind == JsonValueKind.Object && profile.TryGetProperty("b", out var b) ? b.GetInt32() : BlueSlider.Value;
        if (profile.TryGetProperty("brightness", out var brightness)) BrightnessSlider.Value = brightness.GetInt32();
        if (profile.TryGetProperty("speed", out var speed)) SpeedSlider.Value = speed.GetDouble();
        if (profile.TryGetProperty("effect", out var effect) && effect.ValueKind == JsonValueKind.String)
            Effect_Click(new System.Windows.Controls.Button { Tag = effect.GetString() }, new RoutedEventArgs());
    }

    private void DeleteProfile_Click(object sender, RoutedEventArgs e)
    {
        if (ProfileCombo.SelectedItem is not string name) return;
        var profiles = AppStateStore.LoadProfiles();
        profiles.Remove(name);
        AppStateStore.SaveProfiles(profiles);
        RefreshProfiles();
    }

    private void RgbToggle_Click(object sender, RoutedEventArgs e) =>
        SetRgbEnabled(!_state.RgbEnabled);

    private void SetRgbEnabled(bool enabled)
    {
        _state = _state with { RgbEnabled = enabled };
        UpdateRgbPowerSelection(enabled);
        QueueSave();
        SendHardwareCommand(new { cmd = enabled ? "RGB_ON" : "RGB_OFF" },
            enabled ? "RGB turned on" : "RGB turned off");
    }

    private void NavKeyboard_Click(object sender, RoutedEventArgs e) => SelectKeyboard();
    private void NavPower_Click(object sender, RoutedEventArgs e) => SelectPage(PowerPage);
    private void NavSettings_Click(object sender, RoutedEventArgs e) => SelectPage(SettingsPage);

    private void SelectKeyboard() => SelectPage(KeyboardPage);

    private void SelectPage(UIElement page)
    {
        KeyboardPage.Visibility = page == KeyboardPage ? Visibility.Visible : Visibility.Collapsed;
        PowerPage.Visibility = page == PowerPage ? Visibility.Visible : Visibility.Collapsed;
        SettingsPage.Visibility = page == SettingsPage ? Visibility.Visible : Visibility.Collapsed;
    }

    private void Minimize_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;

    private void ToggleFullScreen_Click(object sender, RoutedEventArgs e) => ToggleFullScreen();

    private void Window_PreviewKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == Key.F11 || (_isFullScreen && e.Key == Key.Escape))
        {
            ToggleFullScreen();
            e.Handled = true;
        }
    }

    private void ToggleFullScreen()
    {
        var chrome = WindowChrome.GetWindowChrome(this);
        if (!_isFullScreen)
        {
            _windowedBounds = new Rect(Left, Top, Width, Height);
            _windowedState = WindowState;
            _windowedResizeMode = ResizeMode;
            _windowedCaptionHeight = chrome?.CaptionHeight ?? 48;
            _isFullScreen = true;
            SidebarHeaderRow.Height = new GridLength(0);
            TitleBarRow.Height = new GridLength(0);
            if (chrome is not null) chrome.CaptionHeight = 0;
            ResizeMode = ResizeMode.NoResize;
            WindowState = WindowState.Maximized;
            FullScreenButton.ToolTip = "Exit full screen (F11 or Esc)";
        }
        else
        {
            _isFullScreen = false;
            SidebarHeaderRow.Height = new GridLength(48);
            TitleBarRow.Height = new GridLength(48);
            if (chrome is not null) chrome.CaptionHeight = _windowedCaptionHeight;
            ResizeMode = _windowedResizeMode;
            WindowState = WindowState.Normal;
            Left = _windowedBounds.Left;
            Top = _windowedBounds.Top;
            Width = _windowedBounds.Width;
            Height = _windowedBounds.Height;
            WindowState = _windowedState;
            FullScreenButton.ToolTip = "Toggle full screen (F11)";
        }
    }

    private void Close_Click(object sender, RoutedEventArgs e)
    {
        Hide();
    }

    protected override void OnClosed(EventArgs e)
    {
        _effectTimer.Stop();
        _connectionTimer.Stop();
        _systemTelemetryTimer.Stop();
        _rgbSyncTimer.Stop();
        _saveTimer.Stop();
        _batteryApplyTimer.Stop();
        AppStateStore.SaveLastState(_state);
        AppStateStore.UpdateSettings(_state);
        SystemEvents.UserPreferenceChanged -= SystemThemePreferenceChanged;
        _trayIcon?.Dispose();
        _trayAppIcon?.Dispose();
        _pipe.Dispose();
        base.OnClosed(e);
    }
}