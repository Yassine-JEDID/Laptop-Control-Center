using System.Diagnostics;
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
    private const double ScreenSweepPeriodSeconds = 4.0;
    private const double ScreenCaptureIntervalSeconds = 0.030;
    private const int ScreenCaptureGridSize = 24;
    private const int Srccopy = 0x00CC0020;
    private const int ColorOnColor = 3;
    private const uint DibRgbColors = 0;
    private const int MinNativeRgbIntervalMs = 10;
    private const int FnEventBrightnessDown = 0x81; // Fn + Numpad -
    private const int FnEventBrightnessUp = 0x82;   // Fn + Numpad +
    private const int FnEventPrevEffect = 0x83;     // Fn + Numpad /
    private const int FnEventToggleWindow = 0x95;   // Fn + Esc
    private const int FnEventNextEffect = 0x9F;     // Fn + Numpad *
    private const int FnEventTouchpadToggle = 0x5D; // Fn + F1
    private const int FnEventCameraOff = 0xF6;
    private const int FnEventCameraOn = 0xF7;
    private const byte VkCapital = 0x14;
    private const byte VkNumLock = 0x90;
    private const byte VkScroll = 0x91;
    private const int WhKeyboardLl = 13;
    private const int WmKeyUp = 0x0101;
    private const int WmSysKeyUp = 0x0105;
    private static readonly string[] HotkeyEffects =
    [
        "screen_sync",
        "screen_sweep",
        "wave_rgb",
        "breathing",
        "fire",
        "ocean",
        "random_flash",
        "static"
    ];
    private readonly HardwarePipeClient _pipe = new();
    private readonly DispatcherTimer _connectionTimer;
    private readonly DispatcherTimer _rgbSyncTimer;
    private readonly DispatcherTimer _fnHotkeyTimer;
    private readonly DispatcherTimer _effectTimer;
    private readonly DispatcherTimer _saveTimer;
    private readonly DispatcherTimer _systemTelemetryTimer;
    private readonly DispatcherTimer _batteryApplyTimer;
    private static readonly HttpClient UpdateHttpClient = CreateUpdateHttpClient();
    private const string StartupRegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string StartupRegistryValue = "LaptopControlCenter";
    private const string StartupTaskName = "LaptopControlCenter";
    private const string GithubLatestReleaseApiUrl = "https://api.github.com/repos/Yassine-JEDID/Laptop-Control-Center/releases/latest";
    private const string GithubReleasesPageUrl = "https://github.com/Yassine-JEDID/Laptop-Control-Center/releases/latest";
    private AppState _state;
    private string _activeEffect = "static";
    private double _effectPhase;
    private double _breathingLevel = 1;
    private bool _syncingHardwareState;
    private bool _draggingColorWheel;
    private bool _rgbPollInProgress;
    private bool _fnPollInProgress;
    private bool _fnHotkeyInitialized;
    private int _lastFnEvent;
    private byte _lastEcBrightness;
    private int _lastWrittenAppBrightness = -1;
    private bool? _lastNumLockState;
    private bool? _lastScrollLockState;
    private bool? _lastCapsLockState;
    private (int Cpu, int Gpu)? _lastAppliedFanDuty;
    private int _lastCpuTemp = 50;
    private int _lastGpuTemp = 50;
    private DateTime _lastNvmlGpuTempUtc = DateTime.MinValue;
    private bool? _lastOnAc;
    private int? _acPowerModeBeforeBattery;
    private readonly int[] _cpuCurveDraft = [15, 25, 35, 50, 70, 85, 100];
    private readonly int[] _gpuCurveDraft = [15, 25, 35, 50, 70, 85, 100];
    private int? _draggingCpuPoint;
    private int? _draggingGpuPoint;
    private static readonly int[] CurveTemps = [35, 45, 55, 65, 75, 85, 95];
    private LinearGradientBrush? _intensityBrush;
    private GradientStop? _intensityColorStop;
    private delegate IntPtr LowLevelKeyboardProc(int nCode, IntPtr wParam, IntPtr lParam);
    private LowLevelKeyboardProc? _keyboardHookProc;
    private IntPtr _keyboardHookHandle;
    private OsdWindow? _osdWindow;
    private bool _adGuardDnsEnabled;
    private bool _adGuardDnsBusy;
    private bool _wifiResetInProgress;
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
    private static readonly (byte R, byte G, byte B)[] RandomPalette =
    [
        (255, 0, 0), (255, 64, 0), (255, 128, 0), (255, 191, 0),
        (255, 255, 0), (191, 255, 0), (128, 255, 0), (64, 255, 0),
        (0, 255, 0), (0, 255, 64), (0, 255, 128), (0, 255, 191),
        (0, 255, 255), (0, 191, 255), (0, 128, 255), (0, 64, 255),
        (0, 0, 255), (64, 0, 255), (128, 0, 255), (191, 0, 255),
        (255, 0, 255), (255, 0, 191), (255, 0, 128), (255, 0, 64)
    ];
    private (byte R, byte G, byte B)? _screenTargetColor;
    private (byte R, byte G, byte B) _lastScreenOutput;
    private bool _hasScreenOutput;
    private double _whiteBaseR;
    private double _whiteBaseG;
    private double _whiteBaseB;
    private double _whiteMix; // 0 = pure white (255,255,255), 1 = full _whiteBase color
    private const double WhiteTransitionDistanceThreshold = 0.08;
    private const double WhiteSwapMixThreshold = 0.03;
    private readonly Stopwatch _screenClock = new();
    private double _lastScreenTickSeconds;
    private double _lastScreenCaptureSeconds;
    private bool _screenCaptureInProgress;
    private readonly object _captureLock = new();
    private IntPtr _captureMemDc;
    private IntPtr _captureBitmap;
    private IntPtr _captureOldBitmap;
    private IntPtr _captureBits;
    private readonly byte[] _captureBuffer = new byte[ScreenCaptureGridSize * ScreenCaptureGridSize * 4];
    private readonly object _nativeRgbLock = new();
    private (byte R, byte G, byte B)? _pendingNativeRgb;
    private bool _needsRgbModeInit;
    private bool _nativeRgbWorkerRunning;
    private (byte R, byte G, byte B) _randomColor = RandomPalette[0];
    private System.Windows.Forms.NotifyIcon? _trayIcon;
    private System.Drawing.Icon? _trayAppIcon;

    [StructLayout(LayoutKind.Sequential)]
    private struct BitmapInfoHeader
    {
        public uint Size;
        public int Width;
        public int Height;
        public ushort Planes;
        public ushort BitCount;
        public uint Compression;
        public uint SizeImage;
        public int XPelsPerMeter;
        public int YPelsPerMeter;
        public uint ClrUsed;
        public uint ClrImportant;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BitmapInfo
    {
        public BitmapInfoHeader Header;
        public uint Color;
    }

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hwnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hwnd, IntPtr hdc);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateCompatibleDC(IntPtr hdc);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteDC(IntPtr hdc);

    [DllImport("gdi32.dll")]
    private static extern IntPtr SelectObject(IntPtr hdc, IntPtr hObject);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteObject(IntPtr hObject);

    [DllImport("gdi32.dll")]
    private static extern IntPtr CreateDIBSection(
        IntPtr hdc,
        ref BitmapInfo bmi,
        uint usage,
        out IntPtr ppvBits,
        IntPtr hSection,
        uint offset);

    [DllImport("gdi32.dll")]
    private static extern int SetStretchBltMode(IntPtr hdc, int mode);

    [DllImport("gdi32.dll")]
    private static extern bool StretchBlt(
        IntPtr hdcDest,
        int xDest,
        int yDest,
        int widthDest,
        int heightDest,
        IntPtr hdcSrc,
        int xSrc,
        int ySrc,
        int widthSrc,
        int heightSrc,
        int rop);

    [DllImport("gdi32.dll")]
    private static extern bool SetDeviceGammaRamp(IntPtr hdc, ushort[] lpRamp);

    [DllImport("user32.dll")]
    private static extern int GetSystemMetrics(int index);

    [DllImport("user32.dll")]
    private static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);

    [DllImport("user32.dll")]
    private static extern short GetKeyState(int nVirtKey);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr SetWindowsHookExW(int idHook, LowLevelKeyboardProc lpfn, IntPtr hMod, uint dwThreadId);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool UnhookWindowsHookEx(IntPtr hhk);

    [DllImport("user32.dll")]
    private static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr GetModuleHandleW(string? lpModuleName);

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
            SelectKeyboard();
            RgbEngineClient.Init();
            LoadApplicationIcon();
            InitializeColorWheel();
            _state = AppStateStore.Load();
            SystemEvents.UserPreferenceChanged += SystemThemePreferenceChanged;
            SystemEvents.PowerModeChanged += SystemPowerModeChanged;

        _connectionTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        _connectionTimer.Tick += (_, _) =>
        {
            if (IsVisible || _state.FanMode == 6)
                _ = PollStatusAsync();
        };
        _rgbSyncTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(100) };
        _rgbSyncTimer.Tick += (_, _) =>
        {
            if (IsVisible) _ = PollRgbStatusAsync();
        };
        _fnHotkeyTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(150) };
        _fnHotkeyTimer.Tick += (_, _) => _ = PollFnHotkeysAsync();
        AcpiHotkeyListener.EventReceived += OnAcpiHotkeyEvent;
        AcpiHotkeyListener.Start();
        if (!AcpiHotkeyListener.IsListening)
            _fnHotkeyTimer.Start();
        _effectTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(20) };
        _effectTimer.Tick += (_, _) => RenderEffect();
        _saveTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
        _saveTimer.Tick += (_, _) =>
        {
            _saveTimer.Stop();
            AppStateStore.SaveLastState(_state);
            AppStateStore.UpdateSettings(_state);
        };
        _systemTelemetryTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _systemTelemetryTimer.Tick += (_, _) =>
        {
            if (IsVisible)
            {
                _ = PollSystemTelemetryAsync();
                CheckAudioDeviceLost();
            }
        };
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
        IsVisibleChanged += (_, _) =>
        {
            SetUiPollingActive(IsVisible);
            if (IsVisible)
            {
                _ = PollSystemTelemetryAsync();
                _ = PollStatusAsync();
                _ = SyncScreenIntensityAsync();
                CheckAudioDeviceLost();
            }
        };
        Program.StartShowWindowListener(() => Dispatcher.BeginInvoke(ShowWindowFromTray));
        InstallLockKeyHook();
        // RefreshProfiles();
        RestoreState();
        RefreshFavoriteColors();
        SelectKeyboard();
        _ = InitializeHardwareAsync();
        _ = RefreshAdGuardDnsStateAsync();
        _ = RefreshStockSoftwareStatusAsync();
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
        if (_state.EffectSpeeds.TryGetValue(_state.Effect, out var effectSpeed))
            _state = _state with { Speed = Math.Clamp(effectSpeed, 0.1, 3.0) };
        ThemeCombo.SelectedValue = _state.ThemeMode;
        var startOnBoot = IsStartOnBootEnabled();
        _state = _state with { StartOnBoot = startOnBoot };
        _syncingSettingsControls = true;
        StartOnBootCheck.IsChecked = startOnBoot;
        _syncingSettingsControls = false;
        UpdateIgnoreUpdatesUi();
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
        BatteryLowerSlider.Value = Math.Clamp(_state.BatteryChargeLower, BatteryLowerSlider.Minimum, BatteryLowerSlider.Maximum);
        BatteryUpperSlider.Value = Math.Clamp(_state.BatteryChargeUpper, BatteryUpperSlider.Minimum, BatteryUpperSlider.Maximum);
        UpdateColorDisplay(_state.R, _state.G, _state.B);
        UpdateCurrentColorHex();
        UpdateBrightnessCursor();
        BrightnessText.Text = _state.Brightness.ToString();
        SpeedText.Text = $"{_state.Speed / 1.5:0.0}×";
        FanOffsetText.Text = $"+{_state.FanOffset}%";
        SleepTimerText.Text = _state.SleepTimer == 0 ? "Off" : $"{_state.SleepTimer}s";
        UpdateIdleLabels();

        RgbEngineClient.SetColor(_state.R, _state.G, _state.B, persist: false);
        RgbEngineClient.SetSpeed(_state.Speed);
        RgbEngineClient.SetBrightness((byte)_state.Brightness, persist: false);
        RgbEngineClient.SetEnabled(_state.RgbEnabled);
        RgbEngineClient.SetEffect(_state.Effect);

        if (_state.Effect == "breathing")
            StartBreathing();
        else if (_state.Effect is "wave_rgb" or "fire" or "ocean" or "random_flash")
            StartEffect(_state.Effect);
        else if (_state.Effect is "screen_sync" or "screen_sweep")
            StartScreenEffect(_state.Effect);
        else
            _activeEffect = "static";

        if (_state.CpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.CpuFanCurve, _cpuCurveDraft, CurveTemps.Length);
        if (_state.GpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.GpuFanCurve, _gpuCurveDraft, CurveTemps.Length);
        UpdateFanCurveVisibility();
        RedrawFanCurves();
        UpdateEffectSelection();
        UpdateFanModeSelection(_state.FanMode);
        UpdatePowerModeSelection(_state.PowerMode);
        UpdateRgbPowerSelection(_state.RgbEnabled);
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        UpdateBreathingIntensityCursor();
        UpdateSpeedControlVisibility();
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
        var battery = await Task.Run(() => SystemTelemetry.ReadBattery());
        if (battery?.OnAc is bool onAc)
            HandleAcPowerStatusChange(onAc);
        SetUiPollingActive(IsVisible);
        if (IsVisible)
            _ = PollSystemTelemetryAsync();

        // Retry initial hardware reads briefly until EC/InsydeDCHU returns valid fan & battery data.
        for (var attempt = 0; attempt < 4; attempt++)
        {
            await PollStatusAsync();
            if (IsValidTemperature(_lastCpuTemp) && BatteryUpperSlider.Value > 0)
                break;
            await Task.Delay(250);
        }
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
            if (_state.BatteryChargeEnabled)
                _pipe.Send(new { cmd = "SET_BATTERY_CHARGE_LIMIT", lower = _state.BatteryChargeLower, upper = _state.BatteryChargeUpper });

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
        var visible = IsVisible;
        if (!visible && _state.FanMode != 6)
            return;

        await Task.Run(() =>
        {
            if (!visible)
            {
                var bgFan = _pipe.Send(new { cmd = "GET_FAN_STATUS" });
                Dispatcher.BeginInvoke(() => ApplyBackgroundFanStatus(bgFan));
                return;
            }

            var ping = _pipe.Send(new { cmd = "PING" });
            var status = _pipe.Send(new { cmd = "GET_STATUS" });
            var fan = _pipe.Send(new { cmd = "GET_FAN_STATUS" });
            var power = _pipe.Send(new { cmd = "GET_POWER_MODE" });
            var battery = _pipe.Send(new { cmd = "GET_BATTERY_CHARGE_LIMIT" });
            Dispatcher.BeginInvoke(() => ReadStatus(ping, status, fan, power, battery));
        });
    }

    private void ApplyBackgroundFanStatus(JsonElement? fan)
    {
        if (fan is JsonElement fanJson && fanJson.TryGetProperty("data", out var fanData))
        {
            var cpuTemp = ReadInt(fanData, "cpu_temp", -1);
            var gpuTemp = ReadInt(fanData, "gpu_temp", -1);
            if (IsValidTemperature(cpuTemp)) _lastCpuTemp = cpuTemp;
            if (IsValidTemperature(gpuTemp)) _lastGpuTemp = gpuTemp;
            if (_state.FanMode == 6)
                ApplySoftwareFanCurves();
        }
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
                CpuPower = SystemTelemetry.ReadCpuPowerWatts(),
                CpuUsage = SystemTelemetry.ReadCpuUsagePercent(),
                Ram = SystemTelemetry.ReadMemoryUsage(),
                Gpu = SystemTelemetry.ReadGpu(),
                Battery = SystemTelemetry.ReadBattery()
            });
            ReadSystemTelemetry(
                snapshot.CpuName,
                snapshot.CpuFrequency,
                snapshot.CpuPower,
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
        double? cpuPowerWatts,
        double? cpuUsage,
        MemoryTelemetry? ram,
        GpuTelemetry? gpu,
        BatteryTelemetry? battery)
    {
        CpuNameText.Text = cpuName;
        CpuNameText.ToolTip = cpuName;
        CpuFrequencyText.Text = FormatFrequency(cpuFrequencyMHz);
        CpuPowerText.Text = cpuPowerWatts is double cpuPower ? $"{cpuPower:0.0} W" : "-- W";
        CpuPowerText.Foreground = (System.Windows.Media.Brush)FindResource(cpuPowerWatts is not null ? "Text" : "TextMuted");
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
            _lastGpuTemp = gpuTemperature;
            _lastNvmlGpuTempUtc = DateTime.UtcNow;
            CoolingGpuTempText.Text = $"{gpuTemperature}°C";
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
        if (battery.OnAc == false && _state.FullChargeRestoreUpper > 0)
            RestoreFullChargeLimit("charger unplugged");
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
        UpdateBatteryProfileSelection(lower, upper);
    }

    private void UpdateBatteryProfileSelection(int lower, int upper)
    {
        _syncingBatteryLimits = true;
        try
        {
            if (lower == 95 && upper == 100)
                BatteryMaxRadio.IsChecked = true;
            else if (lower == 70 && upper == 80)
                BatteryRecommendedRadio.IsChecked = true;
            else
                BatteryCustomRadio.IsChecked = true;
        }
        finally
        {
            _syncingBatteryLimits = false;
        }
    }

    private void BatteryProfile_Checked(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded || _syncingBatteryLimits) return;
        if (sender == BatteryMaxRadio)
        {
            _state = _state with { BatteryChargeEnabled = true, BatteryChargeLower = 95, BatteryChargeUpper = 100 };
            ApplyBatteryLimitUiAndHardware(95, 100, "Max (95%–100%)");
        }
        else if (sender == BatteryRecommendedRadio)
        {
            _state = _state with { BatteryChargeEnabled = true, BatteryChargeLower = 70, BatteryChargeUpper = 80 };
            ApplyBatteryLimitUiAndHardware(70, 80, "Recommended (70%–80%)");
        }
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
            if (IsValidTemperature(cpuTemp)) _lastCpuTemp = cpuTemp;
            var hasRecentNvml = (DateTime.UtcNow - _lastNvmlGpuTempUtc).TotalSeconds < 5;
            if (!hasRecentNvml && IsValidTemperature(gpuTemp))
                _lastGpuTemp = gpuTemp;
            if (_state.FanMode == 6)
                ApplySoftwareFanCurves();
            if (!IsVisible) return;
            var cpuRpm = ReadInt(fanData, "CPU_FAN_rpm", -1);
            var gpuRpm = ReadInt(fanData, "GPU_FAN_rpm", -1);
            CoolingCpuTempText.Text = IsValidTemperature(cpuTemp) ? $"{cpuTemp}°C" : "--°C";
            if (!hasRecentNvml && IsValidTemperature(gpuTemp))
                CoolingGpuTempText.Text = $"{gpuTemp}°C";
            CpuFanSpeedText.Text = cpuRpm >= 0 ? $"{cpuRpm:N0} RPM" : "-- RPM";
            GpuFanSpeedText.Text = gpuRpm >= 0 ? $"{gpuRpm:N0} RPM" : "-- RPM";
            if (_state.FanMode == 6)
                RedrawFanCurves();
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
                var batteryState = _state with
                {
                    BatteryChargeEnabled = true,
                    BatteryChargeLower = lower,
                    BatteryChargeUpper = upper
                };
                var batteryChanged = batteryState != _state;
                _state = batteryState;
                if (batteryChanged) QueueSave();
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
            R = _state.R,
            G = _state.G,
            B = _state.B,
            Brightness = Math.Clamp(ReadInt(hardwareState, "brightness", _state.Brightness), 0, 255),
            FanMode = _state.FanMode == 6 ? 6 : ReadInt(hardwareState, "fan_mode", _state.FanMode),
            FanOffset = Math.Clamp(ReadInt(hardwareState, "fan_offset", _state.FanOffset), 0, 50),
            PowerMode = ReadInt(hardwareState, "power_mode", _state.PowerMode),
            RgbEnabled = ReadBool(hardwareState, "rgb_on", _state.RgbEnabled),
            CameraEnabled = ReadBool(hardwareState, "camera_enabled", _state.CameraEnabled),
            WinKeyLocked = ReadBool(hardwareState, "win_key_locked", _state.WinKeyLocked),
            SwapWinFn = ReadBool(hardwareState, "swap_win_fn", _state.SwapWinFn),
            FnKeyLocked = ReadBool(hardwareState, "fn_key_locked", _state.FnKeyLocked),
            AirplaneMode = ReadBool(hardwareState, "airplane_mode", _state.AirplaneMode),
            BlueLightFilter = Math.Clamp(ReadInt(hardwareState, "blue_light_filter", _state.BlueLightFilter), 0, 10)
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
            if (!BlueLightSlider.IsMouseCaptureWithin) BlueLightSlider.Value = _state.BlueLightFilter;
        }
        finally
        {
            _syncingHardwareState = false;
        }

        BlueLightText.Text = _state.BlueLightFilter.ToString();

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
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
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
        if (!IsVisible && _intensityBrush is not null) return;

        var color = System.Windows.Media.Color.FromRgb(red, green, blue);
        if (_intensityBrush is null || _intensityColorStop is null)
        {
            _intensityColorStop = new GradientStop(color, 0);
            _intensityBrush = new LinearGradientBrush
            {
                StartPoint = new System.Windows.Point(0, 0),
                EndPoint = new System.Windows.Point(0, 1)
            };
            _intensityBrush.GradientStops.Add(_intensityColorStop);
            _intensityBrush.GradientStops.Add(new GradientStop(Colors.Black, 1));
            IntensityGradient.Background = _intensityBrush;
        }
        else
        {
            _intensityColorStop.Color = color;
        }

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
        if (_state.CpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.CpuFanCurve, _cpuCurveDraft, CurveTemps.Length);
        if (_state.GpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.GpuFanCurve, _gpuCurveDraft, CurveTemps.Length);
        UpdateFanCurveVisibility();
        RedrawFanCurves();
        UpdateEffectSelection();
        UpdateFanModeSelection(_state.FanMode);
        UpdatePowerModeSelection(_state.PowerMode);
        UpdateRgbPowerSelection(_state.RgbEnabled);
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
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
        client.DefaultRequestHeaders.UserAgent.ParseAdd($"ControlCenter/{GetApplicationVersion()}");
        client.DefaultRequestHeaders.Accept.ParseAdd("application/vnd.github+json");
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

    private void SystemPowerModeChanged(object sender, PowerModeChangedEventArgs e)
    {
        if (e.Mode == PowerModes.Resume)
        {
            AcpiHotkeyListener.Restart();
            return;
        }
        if (e.Mode == PowerModes.StatusChange)
        {
            _ = Task.Run(() => SystemTelemetry.ReadBattery()).ContinueWith(t =>
            {
                if (t.IsCompletedSuccessfully && t.Result?.OnAc is bool onAc)
                    Dispatcher.BeginInvoke(() => HandleAcPowerStatusChange(onAc));
            });
        }
    }

    private void HandleAcPowerStatusChange(bool onAc)
    {
        var previousOnAc = _lastOnAc;
        _lastOnAc = onAc;
        if (previousOnAc == onAc)
            return;

        if (!onAc)
        {
            if (_state.FullChargeRestoreUpper > 0)
                RestoreFullChargeLimit("charger unplugged");

            if (_state.BatteryPowerSave && _state.PowerMode != 1)
            {
                _acPowerModeBeforeBattery = _state.PowerMode;
                SetPowerMode(1, "Power Saving");
                ShowOsd("🔋", "Battery: Power Saving");
            }
        }
        else if (_acPowerModeBeforeBattery is int previousMode && _state.PowerMode == 1)
        {
            _acPowerModeBeforeBattery = null;
            string[] labels = ["Quiet", "Power Saving", "Performance", "Entertainment"];
            var label = previousMode is >= 0 and < 4 ? labels[previousMode] : "Performance";
            SetPowerMode(previousMode, label);
            ShowOsd("⚡", $"Plugged in: {label}");
        }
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
        var showIndicator = _activeEffect is "breathing" or "random_flash";
        BreathingIntensityCursor.Visibility = showIndicator ? Visibility.Visible : Visibility.Collapsed;
        if (!showIndicator) return;

        const double cursorSize = 12;
        var range = BrightnessSlider.Maximum - BrightnessSlider.Minimum;
        var intensityFactor = _activeEffect == "breathing"
            ? 0.25 + _breathingLevel * 0.75
            : _breathingLevel;
        var intensity = range <= 0
            ? BrightnessSlider.Minimum
            : BrightnessSlider.Minimum +
              (BrightnessSlider.Value - BrightnessSlider.Minimum) * intensityFactor;
        var level = range <= 0 ? 0 : (intensity - BrightnessSlider.Minimum) / range;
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
        if (_state.CpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.CpuFanCurve, _cpuCurveDraft, CurveTemps.Length);
        if (_state.GpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.GpuFanCurve, _gpuCurveDraft, CurveTemps.Length);
        UpdateFanCurveVisibility();
        RedrawFanCurves();
        UpdateEffectSelection();
        QueueSave();
        if (keepBreathing)
            RenderEffect();
        else
            _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r = red, g = green, b = blue }));
    }

    private void UpdateFanModeSelection(int mode)
    {
        UpdateModeSelection(mode, FanAutoButton, FanMaximumButton, FanCustomButton);
        UpdateFanCurveVisibility();
    }

    private void UpdateFanCurveVisibility()
    {
        var custom = _state.FanMode == 6;
        CustomCurveControls.Visibility = custom ? Visibility.Visible : Visibility.Collapsed;
        CustomCurveHintText.Visibility = custom ? Visibility.Collapsed : Visibility.Visible;
        if (custom)
            RedrawFanCurves();
    }

    private void RedrawFanCurves()
    {
        CpuCurveSummaryText.Text = string.Join(" · ", _cpuCurveDraft.Select(duty => $"{duty}%"));
        GpuCurveSummaryText.Text = string.Join(" · ", _gpuCurveDraft.Select(duty => $"{duty}%"));
        DrawFanCurve(CpuFanCurveCanvas, _cpuCurveDraft, _lastCpuTemp, (System.Windows.Media.Brush)FindResource("Accent"));
        DrawFanCurve(GpuFanCurveCanvas, _gpuCurveDraft, _lastGpuTemp, (System.Windows.Media.Brush)FindResource("AccentBlue"));
    }

    private void DrawFanCurve(Canvas canvas, int[] curve, int liveTemp, System.Windows.Media.Brush accentBrush)
    {
        canvas.Children.Clear();
        var width = canvas.ActualWidth;
        var height = canvas.ActualHeight;
        if (width < 40 || height < 40) return;

        const double padLeft = 34;
        const double padRight = 14;
        const double padTop = 12;
        const double padBottom = 24;
        var plotWidth = width - padLeft - padRight;
        var plotHeight = height - padTop - padBottom;
        if (plotWidth <= 0 || plotHeight <= 0) return;

        double TempToX(double temp) => padLeft + Math.Clamp((temp - 30.0) / 70.0, 0.0, 1.0) * plotWidth;
        double DutyToY(double duty) => padTop + (1.0 - Math.Clamp(duty / 100.0, 0.0, 1.0)) * plotHeight;

        var borderBrush = (System.Windows.Media.Brush)FindResource("Border");
        var mutedBrush = (System.Windows.Media.Brush)FindResource("TextMuted");
        var textBrush = (System.Windows.Media.Brush)FindResource("Text");

        foreach (var duty in new[] { 0, 50, 100 })
        {
            var y = DutyToY(duty);
            canvas.Children.Add(new System.Windows.Shapes.Line
            {
                X1 = padLeft,
                X2 = padLeft + plotWidth,
                Y1 = y,
                Y2 = y,
                Stroke = borderBrush,
                StrokeThickness = 1,
                StrokeDashArray = [3, 3]
            });
            var label = new TextBlock
            {
                Text = $"{duty}%",
                Foreground = mutedBrush,
                FontSize = 10
            };
            Canvas.SetLeft(label, 2);
            Canvas.SetTop(label, y - 7);
            canvas.Children.Add(label);
        }

        foreach (var temp in CurveTemps)
        {
            var x = TempToX(temp);
            canvas.Children.Add(new System.Windows.Shapes.Line
            {
                X1 = x,
                X2 = x,
                Y1 = padTop,
                Y2 = padTop + plotHeight,
                Stroke = borderBrush,
                StrokeThickness = 1,
                StrokeDashArray = [3, 3]
            });
            var label = new TextBlock
            {
                Text = $"{temp}°C",
                Foreground = mutedBrush,
                FontSize = 10
            };
            Canvas.SetLeft(label, x - 12);
            Canvas.SetTop(label, padTop + plotHeight + 4);
            canvas.Children.Add(label);
        }

        var polyline = new System.Windows.Shapes.Polyline
        {
            Stroke = accentBrush,
            StrokeThickness = 2.5,
            StrokeLineJoin = PenLineJoin.Round
        };
        polyline.Points.Add(new System.Windows.Point(TempToX(30), DutyToY(curve[0])));
        for (var i = 0; i < CurveTemps.Length; i++)
            polyline.Points.Add(new System.Windows.Point(TempToX(CurveTemps[i]), DutyToY(curve[i])));
        polyline.Points.Add(new System.Windows.Point(TempToX(100), DutyToY(curve[^1])));
        canvas.Children.Add(polyline);

        // Live temperature & interpolated duty marker
        var clampedTemp = Math.Clamp(liveTemp, 30, 100);
        var liveDuty = EvaluateFanCurve(clampedTemp, curve);
        var liveX = TempToX(clampedTemp);
        var liveY = DutyToY(liveDuty);
        canvas.Children.Add(new System.Windows.Shapes.Line
        {
            X1 = liveX,
            X2 = liveX,
            Y1 = padTop,
            Y2 = padTop + plotHeight,
            Stroke = accentBrush,
            Opacity = 0.35,
            StrokeThickness = 1.5
        });
        var liveDot = new System.Windows.Shapes.Ellipse
        {
            Width = 8,
            Height = 8,
            Fill = textBrush,
            Stroke = accentBrush,
            StrokeThickness = 2
        };
        Canvas.SetLeft(liveDot, liveX - 4);
        Canvas.SetTop(liveDot, liveY - 4);
        canvas.Children.Add(liveDot);

        for (var i = 0; i < CurveTemps.Length; i++)
        {
            var x = TempToX(CurveTemps[i]);
            var y = DutyToY(curve[i]);
            var handle = new System.Windows.Shapes.Ellipse
            {
                Width = 14,
                Height = 14,
                Fill = accentBrush,
                Stroke = textBrush,
                StrokeThickness = 2,
                Cursor = System.Windows.Input.Cursors.SizeNS,
                ToolTip = $"{CurveTemps[i]}°C → {curve[i]}%"
            };
            Canvas.SetLeft(handle, x - 7);
            Canvas.SetTop(handle, y - 7);
            canvas.Children.Add(handle);
        }
    }

    private void CpuFanCurveCanvas_SizeChanged(object sender, SizeChangedEventArgs e) => RedrawFanCurves();
    private void GpuFanCurveCanvas_SizeChanged(object sender, SizeChangedEventArgs e) => RedrawFanCurves();

    private void CpuFanCurve_MouseDown(object sender, MouseButtonEventArgs e) =>
        StartCurveDrag(CpuFanCurveCanvas, _cpuCurveDraft, e.GetPosition(CpuFanCurveCanvas), ref _draggingCpuPoint);

    private void CpuFanCurve_MouseMove(object sender, System.Windows.Input.MouseEventArgs e) =>
        MoveCurveDrag(CpuFanCurveCanvas, _cpuCurveDraft, e.GetPosition(CpuFanCurveCanvas), _draggingCpuPoint);

    private void CpuFanCurve_MouseUp(object sender, MouseButtonEventArgs e) =>
        EndCurveDrag(CpuFanCurveCanvas, ref _draggingCpuPoint);

    private void GpuFanCurve_MouseDown(object sender, MouseButtonEventArgs e) =>
        StartCurveDrag(GpuFanCurveCanvas, _gpuCurveDraft, e.GetPosition(GpuFanCurveCanvas), ref _draggingGpuPoint);

    private void GpuFanCurve_MouseMove(object sender, System.Windows.Input.MouseEventArgs e) =>
        MoveCurveDrag(GpuFanCurveCanvas, _gpuCurveDraft, e.GetPosition(GpuFanCurveCanvas), _draggingGpuPoint);

    private void GpuFanCurve_MouseUp(object sender, MouseButtonEventArgs e) =>
        EndCurveDrag(GpuFanCurveCanvas, ref _draggingGpuPoint);

    private void StartCurveDrag(Canvas canvas, int[] curve, System.Windows.Point point, ref int? draggingIndex)
    {
        var width = canvas.ActualWidth;
        const double padLeft = 34;
        const double padRight = 14;
        var plotWidth = width - padLeft - padRight;
        if (plotWidth <= 0) return;

        var bestIndex = 0;
        var bestDistance = double.MaxValue;
        for (var i = 0; i < CurveTemps.Length; i++)
        {
            var px = padLeft + Math.Clamp((CurveTemps[i] - 30.0) / 70.0, 0.0, 1.0) * plotWidth;
            var distance = Math.Abs(point.X - px);
            if (distance < bestDistance)
            {
                bestDistance = distance;
                bestIndex = i;
            }
        }

        draggingIndex = bestIndex;
        canvas.CaptureMouse();
        UpdateCurvePointFromY(canvas, curve, bestIndex, point.Y);
    }

    private void MoveCurveDrag(Canvas canvas, int[] curve, System.Windows.Point point, int? draggingIndex)
    {
        if (draggingIndex is not int index) return;
        UpdateCurvePointFromY(canvas, curve, index, point.Y);
    }

    private static void EndCurveDrag(Canvas canvas, ref int? draggingIndex)
    {
        if (draggingIndex is null) return;
        draggingIndex = null;
        canvas.ReleaseMouseCapture();
    }

    private void UpdateCurvePointFromY(Canvas canvas, int[] curve, int index, double y)
    {
        const double padTop = 12;
        const double padBottom = 24;
        var plotHeight = canvas.ActualHeight - padTop - padBottom;
        if (plotHeight <= 0) return;

        var normalized = 1.0 - Math.Clamp((y - padTop) / plotHeight, 0.0, 1.0);
        var duty = (int)Math.Round(normalized * 20.0) * 5; // snap to 5%
        curve[index] = Math.Clamp(duty, 0, 100);
        RedrawFanCurves();
    }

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
        AppStateStore.UpdateSettings(_state);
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
        if (_state.CpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.CpuFanCurve, _cpuCurveDraft, CurveTemps.Length);
        if (_state.GpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.GpuFanCurve, _gpuCurveDraft, CurveTemps.Length);
        UpdateFanCurveVisibility();
        RedrawFanCurves();
        UpdateEffectSelection();
        UpdateRgbPowerSelection(true);
        QueueSave();
        if (RgbEngineClient.IsAvailable)
            RgbEngineClient.SetColor(r, g, b, !keepBreathing);
        else if (keepBreathing)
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
        _lastWrittenAppBrightness = value;
        QueueSave();
        if (RgbEngineClient.IsAvailable)
            _ = Task.Run(() => RgbEngineClient.SetBrightness((byte)value, persist: true));
        else
            _ = Task.Run(() => _pipe.Send(new { cmd = "SET_BRIGHTNESS", value }));
    }

    private void SpeedChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        var value = Math.Round(SpeedSlider.Value, 2);
        SpeedText.Text = $"{value / 1.5:0.0}×";
        _state = _state with { Speed = value };
        RgbEngineClient.SetSpeed(value);
        var speeds = new Dictionary<string, double>(_state.EffectSpeeds, StringComparer.OrdinalIgnoreCase)
        {
            [_activeEffect] = value
        };
        _state = _state with { EffectSpeeds = speeds };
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
        var savedSpeeds = new Dictionary<string, double>(_state.EffectSpeeds, StringComparer.OrdinalIgnoreCase);
        var selectedSpeed = savedSpeeds.TryGetValue(effect, out var storedSpeed) ? storedSpeed : _state.Speed;
        _state = _state with { Effect = effect, Speed = Math.Clamp(selectedSpeed, 0.1, 3.0) };
        SpeedSlider.Value = _state.Speed;
        SpeedText.Text = $"{_state.Speed / 1.5:0.0}×";
        UpdateSpeedControlVisibility();
        UpdateBreathingIntensityCursor();
        if (_state.CpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.CpuFanCurve, _cpuCurveDraft, CurveTemps.Length);
        if (_state.GpuFanCurve.Length == CurveTemps.Length)
            Array.Copy(_state.GpuFanCurve, _gpuCurveDraft, CurveTemps.Length);
        UpdateFanCurveVisibility();
        RedrawFanCurves();
        UpdateEffectSelection();
        QueueSave();

        RgbEngineClient.SetSpeed(_state.Speed);
        if (effect is "breathing" or "wave_rgb" or "fire" or "ocean" or "random_flash")
            StartEffect(effect);
        else if (effect is "screen_sync" or "screen_sweep")
            StartScreenEffect(effect);
        else if (effect == "static")
        {
            var r = _state.R;
            var g = _state.G;
            var b = _state.B;
            if (RgbEngineClient.IsAvailable)
            {
                RgbEngineClient.SetColor(r, g, b, persist: false);
                RgbEngineClient.SetEffect("static");
            }
            else
            {
                _ = Task.Run(() => _pipe.Send(new { cmd = "SET_RGB", r, g, b }));
            }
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
        _breathingLevel = effect == "random_flash" ? 0 : 1;
        _needsRgbModeInit = true;
        UpdateBreathingIntensityCursor();
        RgbEngineClient.SetEffect(effect);
        if (IsVisible)
            _effectTimer.Start();
    }

    private void StartScreenEffect(string effect)
    {
        _activeEffect = effect;
        _effectPhase = 0;
        _screenTargetColor = null;
        _hasScreenOutput = false;
        _screenCaptureInProgress = false;
        _needsRgbModeInit = true;
        _lastScreenTickSeconds = 0;
        _lastScreenCaptureSeconds = -ScreenCaptureIntervalSeconds;
        _screenClock.Restart();
        RgbEngineClient.SetEffect(effect);
        if (IsVisible)
            _effectTimer.Start();
        ConnectionText.Text = effect == "screen_sweep" ? "Screen Sweep active" : "Screen Sync active";
    }

    private void StartBreathing()
    {
        _activeEffect = "breathing";
        _effectPhase = 0;
        _breathingLevel = 1;
        UpdateBreathingIntensityCursor();
        RgbEngineClient.SetEffect("breathing");
        if (IsVisible)
            _effectTimer.Start();
    }

    private void RenderEffect()
    {
        if (RgbEngineClient.IsAvailable)
        {
            if (!IsVisible || _activeEffect == "static") return;
            if (RgbEngineClient.TryGetLiveState(out var liveR, out var liveG, out var liveB, out var liveLevel))
            {
                UpdateColorDisplay(liveR, liveG, liveB);
                if (_activeEffect is "breathing" or "random_flash")
                {
                    _breathingLevel = liveLevel;
                    UpdateBreathingIntensityCursor();
                }
            }
            return;
        }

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
            const double cycle = 240;
            if (_effectPhase <= 0 || _effectPhase >= cycle)
            {
                _effectPhase = 0;
                var previousIndex = Array.IndexOf(RandomPalette, _randomColor);
                var index = _effectRandom.Next(RandomPalette.Length - 1);
                if (previousIndex >= 0 && index >= previousIndex) index++;
                _randomColor = RandomPalette[index];
            }
            // Phase 0 is the dark trough; select the next color there so the
            // color never changes halfway through a visible breath.
            var level = (1.0 - Math.Cos(_effectPhase / cycle * 2 * Math.PI)) * 0.5;
            _breathingLevel = level;
            UpdateBreathingIntensityCursor();
            PushNativeRgb((byte)(_randomColor.R * level), (byte)(_randomColor.G * level), (byte)(_randomColor.B * level));
            _effectPhase += effectSpeed;
        }
        else if (_activeEffect is "screen_sync" or "screen_sweep")
        {
            var screenEffect = _activeEffect;
            var now = _screenClock.Elapsed.TotalSeconds;
            var dt = Math.Clamp(now - _lastScreenTickSeconds, 0.001, 0.1);
            _lastScreenTickSeconds = now;

            if (screenEffect == "screen_sweep")
                _effectPhase = (_effectPhase + dt / ScreenSweepPeriodSeconds * effectSpeed) % 1.0;

            if (!_screenCaptureInProgress && now - _lastScreenCaptureSeconds >= ScreenCaptureIntervalSeconds)
            {
                _screenCaptureInProgress = true;
                _lastScreenCaptureSeconds = now;
                var phase = _effectPhase;
                var sweep = screenEffect == "screen_sweep";
                _ = Task.Run(() => CaptureScreenRgb(sweep, phase))
                    .ContinueWith(completed => Dispatcher.BeginInvoke(new Action(() =>
                    {
                        _screenCaptureInProgress = false;
                        if (screenEffect != _activeEffect || completed.IsFaulted || completed.Result is null) return;
                        _screenTargetColor = completed.Result;
                    })));
            }

            StepScreenFilter(dt, screenEffect, effectSpeed);
        }
    }

    private void StepScreenFilter(double dt, string screenEffect, double effectSpeed)
    {
        if (_screenTargetColor is not { } target) return;

        var targetIsWhite = target.R == 255 && target.G == 255 && target.B == 255;

        if (!_hasScreenOutput)
        {
            _whiteBaseR = target.R;
            _whiteBaseG = target.G;
            _whiteBaseB = target.B;
            _whiteMix = targetIsWhite ? 0.0 : 1.0;
            _lastScreenOutput = target;
            _hasScreenOutput = true;
            PushNativeRgb(target.R, target.G, target.B);
            return;
        }

        // Two-stage exponential low-pass filter that passes through pure white
        // (255, 255, 255) on every significant color change (inverse of avoiding
        // the origin in IQ modulation): pull saturation/mix -> 0 (white), swap
        // base color at white, then bloom mix -> 1 into the new target color.
        var tau = screenEffect == "screen_sweep"
            ? Math.Clamp(0.055 / Math.Max(effectSpeed, 0.75), 0.028, 0.075)
            : 0.080;
        var alpha = 1.0 - Math.Exp(-dt / tau);

        var dr = target.R - _whiteBaseR;
        var dg = target.G - _whiteBaseG;
        var db = target.B - _whiteBaseB;
        var distance = Math.Sqrt(dr * dr + dg * dg + db * db) / 441.6729559;

        if (distance > WhiteTransitionDistanceThreshold)
        {
            // Fade smoothly toward pure white (mix -> 0).
            _whiteMix *= 1.0 - alpha;
            if (_whiteMix <= WhiteSwapMixThreshold)
            {
                _whiteMix = 0.0;
                _whiteBaseR = target.R;
                _whiteBaseG = target.G;
                _whiteBaseB = target.B;
            }
        }
        else
        {
            // Same color family (avoid flashing white on 1-bin quantization noise):
            // gently track target and bloom back to full saturation (unless target is white).
            _whiteBaseR += dr * alpha;
            _whiteBaseG += dg * alpha;
            _whiteBaseB += db * alpha;
            if (targetIsWhite)
                _whiteMix = 0.0;
            else
                _whiteMix += (1.0 - _whiteMix) * alpha;
        }

        var smoothed = (
            R: (byte)Math.Clamp(Math.Round(255.0 - (255.0 - _whiteBaseR) * _whiteMix), 0, 255),
            G: (byte)Math.Clamp(Math.Round(255.0 - (255.0 - _whiteBaseG) * _whiteMix), 0, 255),
            B: (byte)Math.Clamp(Math.Round(255.0 - (255.0 - _whiteBaseB) * _whiteMix), 0, 255));

        if (smoothed != _lastScreenOutput)
        {
            _lastScreenOutput = smoothed;
            PushNativeRgb(smoothed.R, smoothed.G, smoothed.B);
        }
    }

    private void PushNativeRgb(byte r, byte g, byte b)
    {
        UpdateColorDisplay(r, g, b);
        lock (_nativeRgbLock)
        {
            _pendingNativeRgb = (r, g, b);
            if (_nativeRgbWorkerRunning) return;
            _nativeRgbWorkerRunning = true;
        }
        _ = Task.Run(() =>
        {
            var stopwatch = new Stopwatch();
            while (true)
            {
                (byte R, byte G, byte B)? pending;
                bool persist;
                lock (_nativeRgbLock)
                {
                    pending = _pendingNativeRgb;
                    _pendingNativeRgb = null;
                    if (pending is null)
                    {
                        _nativeRgbWorkerRunning = false;
                        return;
                    }
                    persist = _needsRgbModeInit;
                    _needsRgbModeInit = false;
                }
                stopwatch.Restart();
                var color = pending.Value;
                _pipe.Send(new { cmd = "SET_RGB", r = color.R, g = color.G, b = color.B, persist });
                var remaining = MinNativeRgbIntervalMs - (int)stopwatch.ElapsedMilliseconds;
                if (remaining > 0)
                    Thread.Sleep(remaining);
            }
        });
    }

    private bool EnsureCaptureSurface(IntPtr screenDc)
    {
        if (_captureMemDc != IntPtr.Zero && _captureBitmap != IntPtr.Zero && _captureBits != IntPtr.Zero)
            return true;

        DisposeCaptureSurface();
        _captureMemDc = CreateCompatibleDC(screenDc);
        if (_captureMemDc == IntPtr.Zero)
            return false;

        var bmi = new BitmapInfo
        {
            Header = new BitmapInfoHeader
            {
                Size = (uint)Marshal.SizeOf<BitmapInfoHeader>(),
                Width = ScreenCaptureGridSize,
                Height = -ScreenCaptureGridSize, // top-down DIB
                Planes = 1,
                BitCount = 32,
                Compression = 0
            }
        };

        _captureBitmap = CreateDIBSection(screenDc, ref bmi, DibRgbColors, out _captureBits, IntPtr.Zero, 0);
        if (_captureBitmap == IntPtr.Zero || _captureBits == IntPtr.Zero)
        {
            DisposeCaptureSurface();
            return false;
        }

        _captureOldBitmap = SelectObject(_captureMemDc, _captureBitmap);
        SetStretchBltMode(_captureMemDc, ColorOnColor);
        return true;
    }

    private void DisposeCaptureSurface()
    {
        if (_captureMemDc != IntPtr.Zero && _captureOldBitmap != IntPtr.Zero)
        {
            SelectObject(_captureMemDc, _captureOldBitmap);
            _captureOldBitmap = IntPtr.Zero;
        }
        if (_captureBitmap != IntPtr.Zero)
        {
            DeleteObject(_captureBitmap);
            _captureBitmap = IntPtr.Zero;
        }
        if (_captureMemDc != IntPtr.Zero)
        {
            DeleteDC(_captureMemDc);
            _captureMemDc = IntPtr.Zero;
        }
        _captureBits = IntPtr.Zero;
    }

    private (byte R, byte G, byte B)? CaptureScreenRgb(bool sweep, double phase)
    {
        lock (_captureLock)
        {
            var hdc = GetDC(IntPtr.Zero);
            if (hdc == IntPtr.Zero) return null;
            try
            {
                if (!EnsureCaptureSurface(hdc))
                    return null;

                var width = GetSystemMetrics(0);
                var height = GetSystemMetrics(1);
                if (width <= 0 || height <= 0) return null;

                var apertureWidth = sweep ? Math.Max(32, width / 8) : width / 2;
                var apertureHeight = sweep ? Math.Max(64, (int)(height * 0.8)) : height / 2;
                var travel = Math.Max(0, width - apertureWidth);
                var cycle = phase % 1.0;
                if (cycle < 0) cycle += 1.0;
                var sweepProgress = cycle <= 0.5 ? cycle * 2.0 : 2.0 - cycle * 2.0;
                var left = sweep ? (int)(travel * sweepProgress) : width / 4;
                var top = (height - apertureHeight) / 2;

                if (!StretchBlt(
                        _captureMemDc,
                        0,
                        0,
                        ScreenCaptureGridSize,
                        ScreenCaptureGridSize,
                        hdc,
                        left,
                        top,
                        apertureWidth,
                        apertureHeight,
                        Srccopy))
                {
                    return null;
                }

                Marshal.Copy(_captureBits, _captureBuffer, 0, _captureBuffer.Length);

                var histogram = new int[4096];
                var sampleCount = 0;
                for (var i = 0; i < _captureBuffer.Length; i += 4)
                {
                    var blue = _captureBuffer[i];
                    var green = _captureBuffer[i + 1];
                    var red = _captureBuffer[i + 2];
                    var max = Math.Max(red, Math.Max(green, blue));
                    var min = Math.Min(red, Math.Min(green, blue));
                    var chroma = max - min;
                    if (chroma <= 30 || (max >= 235 && chroma <= 45)) continue;
                    var bin = ((red >> 4) << 8) | ((green >> 4) << 4) | (blue >> 4);
                    histogram[bin] += chroma;
                    sampleCount++;
                }

                if (sampleCount < 10)
                    return (255, 255, 255);

                var best = 0;
                for (var i = 1; i < histogram.Length; i++)
                    if (histogram[i] > histogram[best]) best = i;

                var r = ((best >> 8) & 0xF) * 17;
                var g = ((best >> 4) & 0xF) * 17;
                var b = (best & 0xF) * 17;
                var peak = Math.Max(r, Math.Max(g, b));
                if (peak <= 0) return (255, 255, 255);
                return (
                    (byte)Math.Min(255, r * 255 / peak),
                    (byte)Math.Min(255, g * 255 / peak),
                    (byte)Math.Min(255, b * 255 / peak));
            }
            finally
            {
                ReleaseDC(IntPtr.Zero, hdc);
            }
        }
    }

    private void UpdateSpeedControlVisibility()
    {
        var visible = _activeEffect is not ("static" or "screen_sync");
        SpeedLabel.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        SpeedText.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        SpeedSlider.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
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
        var cpuCurve = (int[])_cpuCurveDraft.Clone();
        var gpuCurve = (int[])_gpuCurveDraft.Clone();
        _state = _state with
        {
            FanMode = 6,
            SeparateFanCurves = true,
            CpuFanCurve = cpuCurve,
            GpuFanCurve = gpuCurve
        };
        UpdateFanModeSelection(6);
        QueueSave();
        _lastAppliedFanDuty = null;
        ApplySoftwareFanCurves();
        ConnectionStatusPanel.Visibility = Visibility.Visible;
        ConnectionText.Text = "Separate CPU & GPU fan curves applied";
    }

    private void ApplySoftwareFanCurves()
    {
        var cpuDuty = EvaluateFanCurve(_lastCpuTemp, _state.CpuFanCurve);
        var gpuDuty = EvaluateFanCurve(_lastGpuTemp, _state.GpuFanCurve);
        if (_lastAppliedFanDuty == (cpuDuty, gpuDuty)) return;
        _lastAppliedFanDuty = (cpuDuty, gpuDuty);
        _ = Task.Run(() => _pipe.Send(new { cmd = "SET_FAN_DUTY", cpu = cpuDuty, gpu = gpuDuty }));
    }

    private static int EvaluateFanCurve(int temp, int[] curve)
    {
        if (curve.Length != CurveTemps.Length) return 50;
        if (temp <= CurveTemps[0]) return curve[0];
        for (var i = 0; i < CurveTemps.Length - 1; i++)
        {
            var t0 = CurveTemps[i];
            var t1 = CurveTemps[i + 1];
            if (temp <= t1)
                return (int)Math.Round(curve[i] + (curve[i + 1] - curve[i]) * ((temp - t0) / (double)(t1 - t0)));
        }
        return curve[^1];
    }

    private void FanMode_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button { Tag: string modeText } || !int.TryParse(modeText, out var mode)) return;
        SetFanMode(mode, modeText);
    }

    private void SetFanMode(int mode, string label)
    {
        _state = _state with { FanMode = mode, SeparateFanCurves = mode == 6 };
        _lastAppliedFanDuty = null;
        UpdateFanModeSelection(mode);
        QueueSave();
        if (mode == 6)
        {
            ApplySoftwareFanCurves();
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = "Separate CPU & GPU fan curves active";
            return;
        }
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
                _state = _state with
                {
                    BatteryChargeEnabled = true,
                    BatteryChargeLower = lower,
                    BatteryChargeUpper = upper,
                    FullChargeRestoreLower = 0,
                    FullChargeRestoreUpper = 0
                };
                UpdateQuickToggleIndicators(force: true);
                QueueSave();
                AppStateStore.UpdateSettings(_state);
                var limitsMatchCurrentValues =
                    lower == (int)Math.Round(BatteryLowerSlider.Value) &&
                    upper == (int)Math.Round(BatteryUpperSlider.Value);
                if (limitsMatchCurrentValues)
                {
                    _batteryLimitsDirty = false;
                    var ecLimits = _pipe.Send(new { cmd = "GET_BATTERY_CHARGE_LIMIT" });
                    if (ecLimits is JsonElement ecJson &&
                        ecJson.TryGetProperty("data", out var ecData) &&
                        ecData.ValueKind == JsonValueKind.Object)
                    {
                        var ecLower = ReadInt(ecData, "lower", lower);
                        var ecUpper = ReadInt(ecData, "upper", upper);
                        if (ecLower > 0 && ecUpper > ecLower)
                        {
                            lower = ecLower;
                            upper = ecUpper;
                            _syncingBatteryLimits = true;
                            try
                            {
                                BatteryLowerSlider.Value = lower;
                                BatteryUpperSlider.Value = upper;
                                _state = _state with
                                {
                                    BatteryChargeEnabled = true,
                                    BatteryChargeLower = lower,
                                    BatteryChargeUpper = upper
                                };
                                QueueSave();
                            }
                            finally
                            {
                                _syncingBatteryLimits = false;
                            }
                            UpdateBatteryLimitMarkers();
                        }
                    }
                }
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
        if (RunSchtasks($"/Query /TN \"{StartupTaskName}\"") == 0)
            return true;

        using var key = Registry.CurrentUser.OpenSubKey(StartupRegistryPath, writable: false);
        return key?.GetValue(StartupRegistryValue) is string;
    }

    private static void SetStartOnBootEnabled(bool enabled)
    {
        // Remove legacy Run-key entries since elevated apps in Run are blocked or prompt UAC at logon.
        using (var key = Registry.CurrentUser.OpenSubKey(StartupRegistryPath, writable: true))
        {
            key?.DeleteValue(StartupRegistryValue, throwOnMissingValue: false);
        }
        try
        {
            using var lmKey = Registry.LocalMachine.OpenSubKey(StartupRegistryPath, writable: true);
            lmKey?.DeleteValue("Control Center", throwOnMissingValue: false);
        }
        catch
        {
        }

        if (TrySetStartupViaService(enabled))
            return;

        if (enabled)
        {
            var appHostPath = Path.Combine(AppContext.BaseDirectory, "ControlCenter.App.exe");
            var taskRun = File.Exists(appHostPath)
                ? $"\\\"{appHostPath}\\\" --tray"
                : $"\\\"{Environment.ProcessPath ?? "dotnet"}\\\" \\\"{Assembly.GetExecutingAssembly().Location}\\\" --tray";
            var arguments = $"/Create /TN \"{StartupTaskName}\" /TR \"{taskRun}\" /SC ONLOGON /RL HIGHEST /F";
            var exitCode = RunSchtasks(arguments, out var error);
            if (exitCode != 0 && error.Contains("Access is denied", StringComparison.OrdinalIgnoreCase))
                exitCode = RunSchtasksElevated(arguments, out error);
            if (exitCode != 0)
                throw new UnauthorizedAccessException(string.IsNullOrWhiteSpace(error) ? $"schtasks exited with code {exitCode}." : error.Trim());
        }
        else
        {
            var arguments = $"/Delete /TN \"{StartupTaskName}\" /F";
            var exitCode = RunSchtasks(arguments, out var error);
            if (exitCode != 0 && error.Contains("Access is denied", StringComparison.OrdinalIgnoreCase))
                RunSchtasksElevated(arguments, out _);
        }
    }

    private static bool TrySetStartupViaService(bool enabled)
    {
        try
        {
            using var pipe = new System.IO.Pipes.NamedPipeClientStream(".", "ControlCenter_Svc", System.IO.Pipes.PipeDirection.InOut);
            pipe.Connect(500);
            var cmd = System.Text.Encoding.UTF8.GetBytes(enabled ? "SET_STARTUP:1\n" : "SET_STARTUP:0\n");
            pipe.Write(cmd, 0, cmd.Length);
            pipe.Flush();
            var buf = new byte[64];
            var read = pipe.Read(buf, 0, buf.Length);
            var reply = read > 0 ? System.Text.Encoding.UTF8.GetString(buf, 0, read) : "";
            return reply.StartsWith("OK", StringComparison.Ordinal);
        }
        catch
        {
            return false;
        }
    }

    private static int RunSchtasks(string arguments) => RunSchtasks(arguments, out _);

    private static int RunSchtasks(string arguments, out string error)
    {
        using var process = Process.Start(new ProcessStartInfo
        {
            FileName = "schtasks.exe",
            Arguments = arguments,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        });
        if (process is null)
        {
            error = "Failed to launch schtasks.exe.";
            return -1;
        }
        error = process.StandardError.ReadToEnd();
        process.WaitForExit(5000);
        return process.ExitCode;
    }

    private static int RunSchtasksElevated(string arguments, out string error)
    {
        try
        {
            using var process = Process.Start(new ProcessStartInfo
            {
                FileName = "schtasks.exe",
                Arguments = arguments,
                UseShellExecute = true,
                Verb = "runas",
                WindowStyle = ProcessWindowStyle.Hidden
            });
            if (process is null)
            {
                error = "Failed to launch elevated schtasks.exe.";
                return -1;
            }
            process.WaitForExit(15000);
            error = process.ExitCode == 0 ? string.Empty : $"Elevated schtasks exited with code {process.ExitCode}.";
            return process.ExitCode;
        }
        catch (System.ComponentModel.Win32Exception ex)
        {
            error = ex.Message;
            return ex.NativeErrorCode;
        }
    }

    private void UpdateIdleLabels()
    {
        var t1 = (int)Math.Round(IdleT1Slider.Value);
        var t2 = (int)Math.Round(IdleT2Slider.Value);
        IdleT1Text.Text = FormatDurationSeconds(t1);
        IdleT2Text.Text = FormatDurationSeconds(t2);
    }

    private static string FormatDurationSeconds(int seconds) =>
        seconds >= 60 ? $"{seconds / 60}m {seconds % 60}s" : $"{seconds}s";

    private void IdleSettingsChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded) return;
        _state = _state with
        {
            IdleT1 = (int)Math.Round(IdleT1Slider.Value),
            IdleT2 = (int)Math.Round(IdleT2Slider.Value)
        };
        UpdateIdleLabels();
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

    private void TouchPadToggle_Click(object sender, RoutedEventArgs e)
    {
        var enabled = !_state.TouchpadEnabled;
        keybd_event(17, 0, 0, UIntPtr.Zero);
        keybd_event(91, 0, 0, UIntPtr.Zero);
        keybd_event(135, 0, 0, UIntPtr.Zero);
        keybd_event(17, 0, 2, UIntPtr.Zero);
        keybd_event(91, 0, 2, UIntPtr.Zero);
        keybd_event(135, 0, 2, UIntPtr.Zero);
        _state = _state with { TouchpadEnabled = enabled };
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
    }

    private void CameraToggle_Click(object sender, RoutedEventArgs e)
    {
        var enabled = !_state.CameraEnabled;
        _state = _state with { CameraEnabled = enabled };
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_CAMERA", enabled }, enabled ? "Camera enabled" : "Camera disabled");
    }

    private void WinKeyLockToggle_Click(object sender, RoutedEventArgs e)
    {
        var locked = !_state.WinKeyLocked;
        _state = _state with { WinKeyLocked = locked };
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_WIN_KEY_LOCK", locked }, locked ? "Windows key locked" : "Windows key unlocked");
    }

    private void SwapWinFnToggle_Click(object sender, RoutedEventArgs e)
    {
        var swapped = !_state.SwapWinFn;
        _state = _state with { SwapWinFn = swapped };
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_SWAP_WIN_FN", swapped }, swapped ? "Win & Fn swapped" : "Win & Fn restored");
    }

    private void FnKeyLockToggle_Click(object sender, RoutedEventArgs e)
    {
        var locked = !_state.FnKeyLocked;
        _state = _state with { FnKeyLocked = locked };
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_FN_KEY_LOCK", locked }, locked ? "Fn key locked" : "Fn key unlocked");
    }

    private void AirplaneToggle_Click(object sender, RoutedEventArgs e)
    {
        var enabled = !_state.AirplaneMode;
        _state = _state with { AirplaneMode = enabled };
        BlueLightSlider.Value = _state.BlueLightFilter;
        BlueLightText.Text = _state.BlueLightFilter.ToString();
        ApplyBlueLightGamma(_state.BlueLightFilter);
        _ = SyncScreenIntensityAsync();
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        SendHardwareCommand(new { cmd = "SET_AIRPLANE", enabled }, enabled ? "Airplane mode enabled" : "Airplane mode disabled");
    }

    private bool _syncingScreenIntensity;
    private int _pendingScreenIntensity = -1;
    private int _screenIntensityApplying;

    private async Task SyncScreenIntensityAsync()
    {
        var current = await Task.Run(ScreenBrightnessService.GetBrightness);
        if (!current.HasValue) return;

        _syncingScreenIntensity = true;
        try
        {
            ScreenIntensitySlider.Value = current.Value;
            ScreenIntensityText.Text = $"{current.Value}%";
        }
        finally
        {
            _syncingScreenIntensity = false;
        }
    }

    private void ScreenIntensityChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded || _syncingScreenIntensity || _syncingHardwareState) return;
        var level = Math.Clamp((int)Math.Round(ScreenIntensitySlider.Value), 0, 100);
        ScreenIntensityText.Text = $"{level}%";
        Volatile.Write(ref _pendingScreenIntensity, level);
        if (Interlocked.CompareExchange(ref _screenIntensityApplying, 1, 0) != 0) return;

        _ = Task.Run(() =>
        {
            try
            {
                while (true)
                {
                    var target = Interlocked.Exchange(ref _pendingScreenIntensity, -1);
                    if (target < 0) break;
                    ScreenBrightnessService.SetBrightness(target);
                }
            }
            finally
            {
                Volatile.Write(ref _screenIntensityApplying, 0);
                if (Volatile.Read(ref _pendingScreenIntensity) >= 0 &&
                    Interlocked.CompareExchange(ref _screenIntensityApplying, 1, 0) == 0)
                {
                    var next = Interlocked.Exchange(ref _pendingScreenIntensity, -1);
                    if (next >= 0) ScreenBrightnessService.SetBrightness(next);
                    Volatile.Write(ref _screenIntensityApplying, 0);
                }
            }
        });
    }

    private void BlueLightChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!IsLoaded || _syncingHardwareState) return;
        var level = Math.Clamp((int)Math.Round(BlueLightSlider.Value), 0, 10);
        BlueLightText.Text = level.ToString();
        if (_state.BlueLightFilter == level) return;

        _state = _state with { BlueLightFilter = level };
        ApplyBlueLightGamma(level);
        QueueSave();
        _ = Task.Run(() => _pipe.Send(new { cmd = "SET_BLUE_LIGHT", level }));
    }

    private static void ApplyBlueLightGamma(int level)
    {
        var hdc = GetDC(IntPtr.Zero);
        if (hdc == IntPtr.Zero) return;
        try
        {
            var t = Math.Clamp(level, 0, 10) / 10.0;
            var rScale = 1.0;
            var gScale = 1.0 - 0.16 * t;
            var bScale = 1.0 - 0.45 * t;
            var ramp = new ushort[256 * 3];
            for (var i = 0; i < 256; i++)
            {
                var baseVal = i * 257;
                ramp[i] = (ushort)Math.Clamp((int)Math.Round(baseVal * rScale), 0, 65535);
                ramp[256 + i] = (ushort)Math.Clamp((int)Math.Round(baseVal * gScale), 0, 65535);
                ramp[512 + i] = (ushort)Math.Clamp((int)Math.Round(baseVal * bScale), 0, 65535);
            }
            SetDeviceGammaRamp(hdc, ramp);
        }
        finally
        {
            ReleaseDC(IntPtr.Zero, hdc);
        }
    }

    private void NumLockToggle_Click(object sender, RoutedEventArgs e)
    {
        ToggleVirtualKey(VkNumLock);
        UpdateLockKeyIndicators(force: true);
    }

    private void ScrollLockToggle_Click(object sender, RoutedEventArgs e)
    {
        ToggleVirtualKey(VkScroll);
        UpdateLockKeyIndicators(force: true);
    }

    private void CapsLockToggle_Click(object sender, RoutedEventArgs e)
    {
        ToggleVirtualKey(VkCapital);
        UpdateLockKeyIndicators(force: true);
    }

    private static void ToggleVirtualKey(byte vk)
    {
        const uint extended = 0x0001;
        const uint keyUp = 0x0002;
        var flags = vk == VkNumLock ? extended : 0u;
        keybd_event(vk, 0x45, flags, UIntPtr.Zero);
        keybd_event(vk, 0x45, flags | keyUp, UIntPtr.Zero);
    }

    private static bool IsKeyToggled(byte vk) => (GetKeyState(vk) & 0x0001) != 0;

    private void UpdateLockKeyIndicators(bool force = false)
    {
        var num = IsKeyToggled(VkNumLock);
        var scr = IsKeyToggled(VkScroll);
        var caps = IsKeyToggled(VkCapital);
        if (!force && num == _lastNumLockState && scr == _lastScrollLockState && caps == _lastCapsLockState)
            return;

        _lastNumLockState = num;
        _lastScrollLockState = scr;
        _lastCapsLockState = caps;
        SetToggleButtonVisual(NumLockButton, num);
        SetToggleButtonVisual(ScrollLockButton, scr);
        SetToggleButtonVisual(CapsLockButton, caps);
    }

    private void UpdateQuickToggleIndicators(bool force = false)
    {
        SetToggleButtonVisual(CameraButton, _state.CameraEnabled);
        SetToggleButtonVisual(TouchPadButton, _state.TouchpadEnabled);
        SetToggleButtonVisual(WinKeyLockButton, _state.WinKeyLocked);
        SetToggleButtonVisual(SwapWinFnButton, _state.SwapWinFn);
        SetToggleButtonVisual(FnKeyLockButton, _state.FnKeyLocked);
        SetToggleButtonVisual(AirplaneButton, _state.AirplaneMode);
        SetToggleButtonVisual(AdGuardDnsButton, _adGuardDnsEnabled);
        SetToggleButtonVisual(FullChargeOnceButton, _state.FullChargeRestoreUpper > 0);
        UpdateLockKeyIndicators(force);
    }

    private async Task RefreshAdGuardDnsStateAsync()
    {
        var enabled = await Task.Run(AdGuardDnsService.IsEnabled);
        _adGuardDnsEnabled = enabled;
        SetToggleButtonVisual(AdGuardDnsButton, enabled);
    }

    private async void WifiReset_Click(object sender, RoutedEventArgs e)
    {
        if (_wifiResetInProgress) return;
        _wifiResetInProgress = true;
        WifiResetButton.IsEnabled = false;
        ConnectionStatusPanel.Visibility = Visibility.Visible;
        ConnectionText.Text = "Resetting Wi-Fi adapter…";
        ShowOsd("📶", "Resetting Wi-Fi…");

        try
        {
            var (ok, message) = await Task.Run(WifiResetService.ResetWifiAdapter);
            ConnectionText.Text = message;
            ShowOsd("📶", ok ? "Wi-Fi Reset Complete" : "Wi-Fi Reset Failed");
            if (ok && _adGuardDnsEnabled)
                _ = Task.Run(AdGuardDnsService.Enable);
        }
        finally
        {
            WifiResetButton.IsEnabled = true;
            _wifiResetInProgress = false;
        }
    }

    private async void AdGuardDnsToggle_Click(object sender, RoutedEventArgs e)
    {
        if (_adGuardDnsBusy) return;
        _adGuardDnsBusy = true;
        AdGuardDnsButton.IsEnabled = false;
        var enable = !_adGuardDnsEnabled;

        try
        {
            await Task.Run(() =>
            {
                if (enable)
                    AdGuardDnsService.Enable();
                else
                    AdGuardDnsService.Disable();
            });
            _adGuardDnsEnabled = await Task.Run(AdGuardDnsService.IsEnabled);
            SetToggleButtonVisual(AdGuardDnsButton, _adGuardDnsEnabled);
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = _adGuardDnsEnabled ? "AdGuard DNS enabled" : "Automatic DNS restored";
            ShowOsd("🛡", _adGuardDnsEnabled ? "AdGuard DNS On" : "AdGuard DNS Off");
        }
        finally
        {
            AdGuardDnsButton.IsEnabled = true;
            _adGuardDnsBusy = false;
        }
    }

    private void FullChargeOnceToggle_Click(object sender, RoutedEventArgs e)
    {
        if (_state.FullChargeRestoreUpper > 0)
        {
            RestoreFullChargeLimit("manual toggle");
            return;
        }

        var currentLower = Math.Clamp(_state.BatteryChargeLower, 20, 95);
        var currentUpper = Math.Clamp(_state.BatteryChargeUpper, 30, 100);
        if (_state.BatteryChargeEnabled && currentUpper >= 100)
        {
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = "Battery charge limit is already 100%";
            ShowOsd("🔋", "Already at 100%");
            return;
        }

        _state = _state with
        {
            FullChargeRestoreLower = currentLower,
            FullChargeRestoreUpper = currentUpper,
            BatteryChargeEnabled = true,
            BatteryChargeLower = 95,
            BatteryChargeUpper = 100
        };
        ApplyBatteryLimitUiAndHardware(95, 100, $"Full charge once active (restores {currentLower}%–{currentUpper}% on unplug)");
        ShowOsd("🔋", "Full Charge Once On");
    }

    private void RestoreFullChargeLimit(string reason)
    {
        var restoreLower = Math.Clamp(_state.FullChargeRestoreLower, 20, 95);
        var restoreUpper = Math.Clamp(_state.FullChargeRestoreUpper, 30, 100);
        if (restoreUpper <= 0) return;

        _state = _state with
        {
            FullChargeRestoreLower = 0,
            FullChargeRestoreUpper = 0,
            BatteryChargeEnabled = true,
            BatteryChargeLower = restoreLower,
            BatteryChargeUpper = restoreUpper
        };
        ApplyBatteryLimitUiAndHardware(restoreLower, restoreUpper, $"Charge limit restored to {restoreLower}%–{restoreUpper}% ({reason})");
        ShowOsd("🔋", $"Limit Restored ({restoreUpper}%)");
    }

    private void ApplyBatteryLimitUiAndHardware(int lower, int upper, string statusMessage)
    {
        _syncingBatteryLimits = true;
        try
        {
            BatteryLowerSlider.Value = lower;
            BatteryUpperSlider.Value = upper;
        }
        finally
        {
            _syncingBatteryLimits = false;
        }
        _batteryLimitsDirty = false;
        _batteryApplyTimer.Stop();
        UpdateBatteryLimitMarkers();
        BatteryLimitApplyText.Text = $"Applied {lower}%–{upper}%";
        UpdateQuickToggleIndicators(force: true);
        QueueSave();
        AppStateStore.UpdateSettings(_state);
        SendHardwareCommand(new { cmd = "SET_BATTERY_CHARGE_LIMIT", lower, upper }, statusMessage);
    }

    private void SetToggleButtonVisual(System.Windows.Controls.Button button, bool active)
    {
        button.Background = (System.Windows.Media.Brush)FindResource(active ? "Accent" : "CardHover");
        button.Foreground = (System.Windows.Media.Brush)FindResource(active ? "AccentText" : "Text");
    }

    private async Task RefreshStockSoftwareStatusAsync()
    {
        var items = await Task.Run(StockSoftwareService.Detect);
        var removable = items.Where(i => i.Removable).ToList();
        if (removable.Count == 0)
        {
            StockSoftwareStatusText.Text = "No active stock Clevo Control Center services or apps found. AcpiBridge & keyboard filter drivers are kept untouched.";
            RemoveStockSoftwareButton.IsEnabled = false;
            return;
        }

        StockSoftwareStatusText.Text = string.Join(" · ", removable.Select(i => $"{i.Title} ({i.Detail})"));
        RemoveStockSoftwareButton.IsEnabled = true;
    }

    private async void RemoveStockSoftware_Click(object sender, RoutedEventArgs e)
    {
        var items = await Task.Run(StockSoftwareService.Detect);
        var removable = items.Where(i => i.Removable).ToList();
        if (removable.Count == 0)
        {
            await RefreshStockSoftwareStatusAsync();
            return;
        }

        var summary = string.Join(Environment.NewLine, removable.Select(i => $"• {i.Title}: {i.Detail}"));
        var confirm = System.Windows.MessageBox.Show(
            this,
            $"Remove the following stock Clevo Control Center components?{Environment.NewLine}{Environment.NewLine}{summary}{Environment.NewLine}{Environment.NewLine}AcpiBridge.sys and keyboard/touchpad filter drivers will NOT be touched, and leftover files are moved to the Recycle Bin.",
            "Remove stock Clevo software",
            MessageBoxButton.YesNo,
            MessageBoxImage.Question);
        if (confirm != MessageBoxResult.Yes) return;

        RemoveStockSoftwareButton.IsEnabled = false;
        StockSoftwareStatusText.Text = "Removing stock Clevo software…";

        var (removed, errors) = await Task.Run(StockSoftwareService.RemoveAll);
        await RefreshStockSoftwareStatusAsync();

        if (errors.Count > 0)
        {
            System.Windows.MessageBox.Show(
                this,
                $"Removed {removed} item(s), with errors:{Environment.NewLine}{string.Join(Environment.NewLine, errors)}",
                "Stock software cleanup",
                MessageBoxButton.OK,
                MessageBoxImage.Warning);
        }
        else
        {
            System.Windows.MessageBox.Show(
                this,
                $"Removed {removed} stock Clevo component(s). Control Center will continue handling Fn hotkeys and hardware controls directly.",
                "Stock software cleanup",
                MessageBoxButton.OK,
                MessageBoxImage.Information);
        }
    }

    private async void CheckUpdates_Click(object sender, RoutedEventArgs e)
    {
        var nowUnix = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        if (_state.IgnoreUpdatesUntilUnix > nowUnix)
        {
            var untilLocal = DateTimeOffset.FromUnixTimeSeconds(_state.IgnoreUpdatesUntilUnix).ToLocalTime();
            var checkAnyway = System.Windows.MessageBox.Show(
                this,
                $"Updates are ignored until {untilLocal:g}. Check for updates anyway?",
                "Updates",
                MessageBoxButton.YesNo,
                MessageBoxImage.Information);
            if (checkAnyway != MessageBoxResult.Yes)
                return;
        }

        var updateButton = sender as System.Windows.Controls.Button;
        if (updateButton is not null)
            updateButton.IsEnabled = false;

        try
        {
            using var response = await UpdateHttpClient.GetAsync(GithubLatestReleaseApiUrl);
            if (response.StatusCode == System.Net.HttpStatusCode.NotFound)
            {
                System.Windows.MessageBox.Show(this, $"No GitHub releases published yet (current version {GetApplicationVersion()}).", "Updates", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }
            response.EnsureSuccessStatusCode();

            var jsonText = await response.Content.ReadAsStringAsync();
            using var doc = JsonDocument.Parse(jsonText);
            var root = doc.RootElement;
            var tagName = root.TryGetProperty("tag_name", out var tagProp) ? tagProp.GetString() ?? "" : "";
            var normalizedTag = tagName.Trim().TrimStart('v', 'V');
            if (!Version.TryParse(normalizedTag, out var latestVersion))
                throw new InvalidDataException($"Invalid GitHub release tag: '{tagName}'.");

            var currentVersion = Assembly.GetExecutingAssembly().GetName().Version ?? new Version(2, 4, 0);
            var normalizedCurrent = new Version(currentVersion.Major, currentVersion.Minor, Math.Max(0, currentVersion.Build));
            var normalizedLatest = new Version(latestVersion.Major, latestVersion.Minor, Math.Max(0, latestVersion.Build));
            if (normalizedLatest <= normalizedCurrent)
            {
                System.Windows.MessageBox.Show(this, $"You are up to date (version {GetApplicationVersion()}).", "Updates", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }

            var downloadUrl = GithubReleasesPageUrl;
            if (root.TryGetProperty("html_url", out var htmlProp) && !string.IsNullOrWhiteSpace(htmlProp.GetString()))
                downloadUrl = htmlProp.GetString()!;
            if (root.TryGetProperty("assets", out var assetsProp) && assetsProp.ValueKind == JsonValueKind.Array)
            {
                foreach (var asset in assetsProp.EnumerateArray())
                {
                    var name = asset.TryGetProperty("name", out var nameProp) ? nameProp.GetString() ?? "" : "";
                    var assetUrl = asset.TryGetProperty("browser_download_url", out var urlProp) ? urlProp.GetString() : null;
                    if (name.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) && !string.IsNullOrWhiteSpace(assetUrl))
                    {
                        downloadUrl = assetUrl;
                        break;
                    }
                }
            }

            var latestText = normalizedLatest.Build > 0 ? normalizedLatest.ToString(3) : normalizedLatest.ToString(2);
            var update = System.Windows.MessageBox.Show(
                this,
                $"Version {latestText} is available.\n\nYes: Download installer from GitHub\nNo: Ignore updates for 7 days\nCancel: Dismiss",
                "Update available",
                MessageBoxButton.YesNoCancel,
                MessageBoxImage.Information);
            if (update == MessageBoxResult.Yes)
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                {
                    FileName = downloadUrl,
                    UseShellExecute = true
                });
            }
            else if (update == MessageBoxResult.No)
            {
                _state = _state with { IgnoreUpdatesUntilUnix = DateTimeOffset.UtcNow.AddDays(7).ToUnixTimeSeconds() };
                UpdateIgnoreUpdatesUi();
                QueueSave();
            }
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or InvalidDataException or FormatException or JsonException or System.ComponentModel.Win32Exception)
        {
            System.Windows.MessageBox.Show(this, $"Could not check for updates: {ex.Message}", "Update check failed", MessageBoxButton.OK, MessageBoxImage.Error);
        }
        finally
        {
            if (updateButton is not null)
                updateButton.IsEnabled = true;
        }
    }

    private void IgnoreUpdatesChanged(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded || _syncingSettingsControls) return;
        var ignore = IgnoreUpdatesCheck.IsChecked == true;
        _state = _state with
        {
            IgnoreUpdatesUntilUnix = ignore ? DateTimeOffset.UtcNow.AddDays(7).ToUnixTimeSeconds() : 0
        };
        UpdateIgnoreUpdatesUi();
        QueueSave();
    }

    private void UpdateIgnoreUpdatesUi()
    {
        var nowUnix = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var active = _state.IgnoreUpdatesUntilUnix > nowUnix;
        _syncingSettingsControls = true;
        try
        {
            IgnoreUpdatesCheck.IsChecked = active;
        }
        finally
        {
            _syncingSettingsControls = false;
        }
        UpdateIgnoreStatusText.Text = active
            ? $"Ignored until {DateTimeOffset.FromUnixTimeSeconds(_state.IgnoreUpdatesUntilUnix).ToLocalTime():g}"
            : string.Empty;
    }

    private static string GetApplicationVersion()
    {
        var asm = Assembly.GetExecutingAssembly();
        var info = asm.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(info))
        {
            var plusIndex = info.IndexOf('+');
            return plusIndex > 0 ? info[..plusIndex] : info;
        }
        var version = asm.GetName().Version;
        if (version is null) return "Unknown";
        return version.Build > 0 ? version.ToString(3) : version.ToString(2);
    }

    /* Profiles hidden for now; may be re-enabled in a future version.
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
    */

    private void RgbToggle_Click(object sender, RoutedEventArgs e) =>
        SetRgbEnabled(!_state.RgbEnabled);

    private void SetRgbEnabled(bool enabled)
    {
        _state = _state with { RgbEnabled = enabled };
        UpdateRgbPowerSelection(enabled);
        QueueSave();
        if (RgbEngineClient.IsAvailable)
        {
            _ = Task.Run(() => RgbEngineClient.SetEnabled(enabled));
            ConnectionStatusPanel.Visibility = Visibility.Visible;
            ConnectionText.Text = enabled ? "RGB turned on" : "RGB turned off";
            return;
        }
        SendHardwareCommand(new { cmd = enabled ? "RGB_ON" : "RGB_OFF" },
            enabled ? "RGB turned on" : "RGB turned off");
    }

    private void NavKeyboard_Click(object sender, RoutedEventArgs e) => SelectKeyboard();
    private void NavPower_Click(object sender, RoutedEventArgs e) => SelectPage(PowerPage);
    private void NavAudio_Click(object sender, RoutedEventArgs e)
    {
        SelectPage(AudioPage);
        RefreshAudioDevices();
    }
    private void NavSettings_Click(object sender, RoutedEventArgs e) => SelectPage(SettingsPage);

    private void SelectKeyboard() => SelectPage(KeyboardPage);

    private void SelectPage(UIElement page)
    {
        KeyboardPage.Visibility = page == KeyboardPage ? Visibility.Visible : Visibility.Collapsed;
        PowerPage.Visibility = page == PowerPage ? Visibility.Visible : Visibility.Collapsed;
        AudioPage.Visibility = page == AudioPage ? Visibility.Visible : Visibility.Collapsed;
        SettingsPage.Visibility = page == SettingsPage ? Visibility.Visible : Visibility.Collapsed;

        SetNavButtonActive(NavKeyboard, page == KeyboardPage);
        SetNavButtonActive(NavPower, page == PowerPage);
        SetNavButtonActive(NavAudio, page == AudioPage);
        SetNavButtonActive(NavSettings, page == SettingsPage);
    }

    private void SetNavButtonActive(System.Windows.Controls.Button button, bool active)
    {
        button.Background = active
            ? (System.Windows.Media.Brush)FindResource("CardHover")
            : System.Windows.Media.Brushes.Transparent;
        button.Foreground = (System.Windows.Media.Brush)FindResource(active ? "Accent" : "TextMuted");
    }

    private sealed class AudioDeviceSelection
    {
        public bool Selected { get; set; }
        public float Volume { get; set; } = 1.0f;
        public int DelayMs { get; set; }
    }

    private readonly Dictionary<string, AudioDeviceSelection> _audioSelections = new(StringComparer.OrdinalIgnoreCase);
    private bool _syncingAudioUi;

    private void AudioRefresh_Click(object sender, RoutedEventArgs e) => RefreshAudioDevices();

    private void MultiOutputToggle_Changed(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded || _syncingAudioUi) return;
        AudioRouterClient.ConsumeDeviceLost();
        var multi = MultiOutputToggle.IsChecked == true;
        if (!multi)
        {
            AudioRouterClient.StopRouting();
            var devices = AudioRouterClient.ListOutputs();
            foreach (var dev in devices)
            {
                if (_audioSelections.TryGetValue(dev.Id, out var sel))
                    sel.Selected = dev.IsDefault;
            }
            RefreshAudioDevices();
            return;
        }

        RefreshAudioDevices();
        StartOrUpdateAudioRouting();
    }

    private void RefreshAudioDevices()
    {
        var devices = AudioRouterClient.ListOutputs();
        var multi = MultiOutputToggle.IsChecked == true;
        AudioDevicesPanel.Children.Clear();

        if (devices.Count == 0)
        {
            AudioDevicesPanel.Children.Add(new TextBlock
            {
                Text = "No active audio output devices detected.",
                Foreground = (System.Windows.Media.Brush)FindResource("TextMuted"),
                FontSize = 13,
                Margin = new Thickness(0, 8, 0, 0)
            });
            UpdateAudioRoutingUi();
            return;
        }

        foreach (var dev in devices)
        {
            if (!_audioSelections.TryGetValue(dev.Id, out var sel))
            {
                sel = new AudioDeviceSelection
                {
                    Selected = dev.IsDefault,
                    Volume = dev.Volume,
                    DelayMs = 0
                };
                _audioSelections[dev.Id] = sel;
            }
            else if (!multi)
            {
                sel.Selected = dev.IsDefault;
                sel.Volume = dev.Volume;
            }
            else if (dev.IsDefault)
            {
                sel.Volume = dev.Volume;
            }

            var card = new Border
            {
                Background = (System.Windows.Media.Brush)FindResource("CardHover"),
                BorderBrush = (System.Windows.Media.Brush)FindResource("Border"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(6),
                Padding = new Thickness(14),
                Margin = new Thickness(0, 0, 0, 10)
            };

            var stack = new StackPanel();
            var header = new Grid();
            var titlePanel = new StackPanel { Orientation = System.Windows.Controls.Orientation.Horizontal };

            var check = new System.Windows.Controls.CheckBox
            {
                IsChecked = sel.Selected,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 10, 0)
            };
            var nameText = new TextBlock
            {
                Text = dev.Name,
                Foreground = (System.Windows.Media.Brush)FindResource("Text"),
                FontSize = 14,
                FontWeight = FontWeights.SemiBold,
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis,
                MaxWidth = 560
            };
            titlePanel.Children.Add(check);
            titlePanel.Children.Add(nameText);

            if (dev.IsDefault)
            {
                var badge = new Border
                {
                    Background = (System.Windows.Media.Brush)FindResource("Accent"),
                    CornerRadius = new CornerRadius(4),
                    Padding = new Thickness(7, 2, 7, 2),
                    Margin = new Thickness(10, 0, 0, 0),
                    VerticalAlignment = VerticalAlignment.Center,
                    Child = new TextBlock
                    {
                        Text = "Primary",
                        Foreground = (System.Windows.Media.Brush)FindResource("AccentText"),
                        FontSize = 11,
                        FontWeight = FontWeights.SemiBold
                    }
                };
                titlePanel.Children.Add(badge);
            }

            header.Children.Add(titlePanel);
            stack.Children.Add(header);

            var volGrid = new Grid { Margin = new Thickness(0, 10, 0, 0) };
            volGrid.Children.Add(new TextBlock
            {
                Text = "Sound",
                Foreground = (System.Windows.Media.Brush)FindResource("TextMuted"),
                FontSize = 12
            });
            var volText = new TextBlock
            {
                Text = $"{(int)Math.Round(sel.Volume * 100)}%",
                HorizontalAlignment = System.Windows.HorizontalAlignment.Right,
                Foreground = (System.Windows.Media.Brush)FindResource("Accent"),
                FontWeight = FontWeights.SemiBold,
                FontSize = 12
            };
            volGrid.Children.Add(volText);
            stack.Children.Add(volGrid);

            var volSlider = new Slider
            {
                Minimum = 0,
                Maximum = 100,
                Value = Math.Round(sel.Volume * 100),
                TickFrequency = 1,
                IsSnapToTickEnabled = true
            };
            stack.Children.Add(volSlider);

            Slider? delaySlider = null;
            TextBlock? delayText = null;
            if (multi && !dev.IsDefault)
            {
                var delayGrid = new Grid { Margin = new Thickness(0, 6, 0, 0) };
                delayGrid.Children.Add(new TextBlock
                {
                    Text = "Sync delay (Bluetooth compensation)",
                    Foreground = (System.Windows.Media.Brush)FindResource("TextMuted"),
                    FontSize = 12
                });
                delayText = new TextBlock
                {
                    Text = $"{sel.DelayMs} ms",
                    HorizontalAlignment = System.Windows.HorizontalAlignment.Right,
                    Foreground = (System.Windows.Media.Brush)FindResource("TextMuted"),
                    FontSize = 12
                };
                delayGrid.Children.Add(delayText);
                stack.Children.Add(delayGrid);

                delaySlider = new Slider
                {
                    Minimum = 0,
                    Maximum = 300,
                    Value = sel.DelayMs,
                    TickFrequency = 5,
                    IsSnapToTickEnabled = true
                };
                stack.Children.Add(delaySlider);
            }

            var capturedDev = dev;
            var capturedSel = sel;
            check.Checked += (_, _) =>
            {
                if (_syncingAudioUi) return;
                if (MultiOutputToggle.IsChecked != true)
                {
                    foreach (var kv in _audioSelections)
                        kv.Value.Selected = string.Equals(kv.Key, capturedDev.Id, StringComparison.OrdinalIgnoreCase);
                    AudioRouterClient.SetDefaultDevice(capturedDev.Id);
                    RefreshAudioDevices();
                    return;
                }
                capturedSel.Selected = true;
                StartOrUpdateAudioRouting();
            };
            check.Unchecked += (_, _) =>
            {
                if (_syncingAudioUi) return;
                if (MultiOutputToggle.IsChecked != true)
                {
                    if (capturedDev.IsDefault)
                    {
                        _syncingAudioUi = true;
                        try { check.IsChecked = true; }
                        finally { _syncingAudioUi = false; }
                    }
                    return;
                }
                capturedSel.Selected = false;
                StartOrUpdateAudioRouting();
            };
            volSlider.ValueChanged += (_, _) =>
            {
                var pct = (int)Math.Round(volSlider.Value);
                capturedSel.Volume = pct / 100f;
                volText.Text = $"{pct}%";
                if (capturedDev.IsDefault || MultiOutputToggle.IsChecked != true || !AudioRouterClient.IsRouting())
                    _ = Task.Run(() => AudioRouterClient.SetDeviceVolume(capturedDev.Id, capturedSel.Volume));
                else
                    AudioRouterClient.UpdateTarget(capturedDev.Id, capturedSel.Volume, capturedSel.DelayMs);
            };
            if (delaySlider is not null && delayText is not null)
            {
                delaySlider.ValueChanged += (_, _) =>
                {
                    var ms = (int)Math.Round(delaySlider.Value);
                    capturedSel.DelayMs = ms;
                    delayText.Text = $"{ms} ms";
                    AudioRouterClient.UpdateTarget(capturedDev.Id, capturedSel.Volume, capturedSel.DelayMs);
                };
            }

            card.Child = stack;
            AudioDevicesPanel.Children.Add(card);
        }

        UpdateAudioRoutingUi();
    }

    private void StartOrUpdateAudioRouting()
    {
        if (MultiOutputToggle.IsChecked != true)
        {
            AudioRouterClient.StopRouting();
            UpdateAudioRoutingUi();
            return;
        }

        var devices = AudioRouterClient.ListOutputs();
        var targets = new List<(string Id, float Volume, int DelayMs)>();
        foreach (var dev in devices)
        {
            if (!_audioSelections.TryGetValue(dev.Id, out var sel) || !sel.Selected) continue;
            if (!dev.IsDefault)
                targets.Add((dev.Id, sel.Volume, sel.DelayMs));
        }

        if (targets.Count == 0)
        {
            AudioRouterClient.StopRouting();
            UpdateAudioRoutingUi("Multi-Output ON — toggle on a secondary output device to mirror audio");
            return;
        }

        var ok = AudioRouterClient.StartRouting(targets);
        UpdateAudioRoutingUi(ok
            ? $"Routing system audio to {targets.Count} secondary output{(targets.Count == 1 ? "" : "s")} (+ Primary)"
            : "Failed to start multi-output audio routing");
    }

    private void CheckAudioDeviceLost()
    {
        if (!AudioRouterClient.ConsumeDeviceLost()) return;
        if (MultiOutputToggle.IsChecked != true) return;

        _syncingAudioUi = true;
        try
        {
            MultiOutputToggle.IsChecked = false;
        }
        finally
        {
            _syncingAudioUi = false;
        }

        var devices = AudioRouterClient.ListOutputs();
        foreach (var dev in devices)
        {
            if (_audioSelections.TryGetValue(dev.Id, out var sel))
                sel.Selected = dev.IsDefault;
        }
        RefreshAudioDevices();
        UpdateAudioRoutingUi("Multi-Output disabled — an audio device disconnected");
    }

    private void UpdateAudioRoutingUi(string? customStatus = null)
    {
        var multi = MultiOutputToggle.IsChecked == true;
        var active = AudioRouterClient.IsRouting();
        if (customStatus is not null)
        {
            AudioStatusText.Text = customStatus;
        }
        else if (!multi)
        {
            AudioStatusText.Text = "Single-output mode — toggle Multi-Output ON to mirror audio to multiple devices";
        }
        else if (!active)
        {
            AudioStatusText.Text = "Multi-Output ON — toggle on 2 or more output devices";
        }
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
            WindowContour.BorderThickness = new Thickness(0);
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
            WindowContour.BorderThickness = new Thickness(1);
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
        SetUiPollingActive(false);
        Hide();
    }

    private void OnAcpiHotkeyEvent(int code)
    {
        Dispatcher.BeginInvoke(() =>
        {
            if (_fnHotkeyTimer.IsEnabled)
                _fnHotkeyTimer.Stop();
            HandleFnEvent(code);
        });
    }

    private async Task PollFnHotkeysAsync()
    {
        if (AcpiHotkeyListener.IsListening)
        {
            _fnHotkeyTimer.Stop();
            return;
        }
        if (_fnPollInProgress) return;

        _fnPollInProgress = true;
        try
        {
            var result = await Task.Run(() =>
            {
                var ok = _pipe.TryReadFnState(out var fnEvent, out var ecBrightness);
                return (ok, fnEvent, ecBrightness);
            });
            if (!result.ok) return;

            if (!_fnHotkeyInitialized)
            {
                _lastFnEvent = result.fnEvent;
                _lastEcBrightness = result.ecBrightness;
                _fnHotkeyInitialized = true;
                return;
            }

            if (result.fnEvent != _lastFnEvent)
            {
                _lastFnEvent = result.fnEvent;
                _lastEcBrightness = result.ecBrightness;
                HandleFnEvent(result.fnEvent);
                return;
            }

            if (result.ecBrightness != _lastEcBrightness)
            {
                var previousEc = _lastEcBrightness;
                _lastEcBrightness = result.ecBrightness;
                if (result.ecBrightness != _lastWrittenAppBrightness && result.ecBrightness <= 4)
                {
                    if (previousEc <= 4)
                    {
                        if (result.ecBrightness > previousEc)
                            AdjustBrightness(20);
                        else if (result.ecBrightness < previousEc)
                            AdjustBrightness(-20);
                    }
                    else if (_lastFnEvent == FnEventBrightnessUp)
                        AdjustBrightness(20);
                    else if (_lastFnEvent == FnEventBrightnessDown)
                        AdjustBrightness(-20);
                }
            }
        }
        finally
        {
            _fnPollInProgress = false;
        }
    }

    private void HandleFnEvent(int fnEvent)
    {
        switch (fnEvent)
        {
            case FnEventNextEffect:
                CycleEffect(1);
                ShowEffectOsd(_activeEffect);
                break;
            case FnEventPrevEffect:
                CycleEffect(-1);
                ShowEffectOsd(_activeEffect);
                break;
            case FnEventBrightnessUp:
                AdjustBrightness(20);
                ShowOsd("☀", "Keyboard Brightness", (int)Math.Round(_state.Brightness / 255.0 * 100));
                break;
            case FnEventBrightnessDown:
                AdjustBrightness(-20);
                ShowOsd("☀", "Keyboard Brightness", (int)Math.Round(_state.Brightness / 255.0 * 100));
                break;
            case FnEventToggleWindow:
                ToggleWindowVisibility();
                break;
            case FnEventTouchpadToggle:
                _state = _state with { TouchpadEnabled = !_state.TouchpadEnabled };
                UpdateQuickToggleIndicators(force: true);
                QueueSave();
                ShowOsd("🖱", _state.TouchpadEnabled ? "Touch Pad On" : "Touch Pad Off");
                break;
            case FnEventCameraOff:
            case FnEventCameraOn:
                _state = _state with { CameraEnabled = fnEvent == FnEventCameraOn };
                UpdateQuickToggleIndicators(force: true);
                QueueSave();
                ShowOsd("📷", _state.CameraEnabled ? "Camera On" : "Camera Off");
                break;
        }
    }

    private void CycleEffect(int direction)
    {
        var index = Array.IndexOf(HotkeyEffects, _activeEffect);
        if (index < 0) index = 0;
        var nextIndex = (index + direction + HotkeyEffects.Length) % HotkeyEffects.Length;
        SelectEffect(HotkeyEffects[nextIndex]);
    }

    private void AdjustBrightness(int delta)
    {
        BrightnessSlider.Value = Math.Clamp(BrightnessSlider.Value + delta, BrightnessSlider.Minimum, BrightnessSlider.Maximum);
    }

    private void SetUiPollingActive(bool active)
    {
        RgbEngineClient.SetBackgroundMode(!active);
        if (active)
        {
            _connectionTimer.Start();
            _systemTelemetryTimer.Start();
            if (RgbEngineClient.IsAvailable && _activeEffect != "static")
                _effectTimer.Start();
        }
        else
        {
            _effectTimer.Stop();
            _systemTelemetryTimer.Stop();
            _rgbSyncTimer.Stop();
            if (_state.FanMode != 6)
                _connectionTimer.Stop();
            else
                _connectionTimer.Start();
        }
    }

    private void ShowWindowFromTray()
    {
        Show();
        if (WindowState == WindowState.Minimized)
            WindowState = WindowState.Normal;
        SetUiPollingActive(true);
        Topmost = true;
        Activate();
        Topmost = false;
        Focus();
        UpdateLockKeyIndicators(force: true);
        _ = PollSystemTelemetryAsync();
        _ = PollStatusAsync();
    }

    private bool IsWindowOnTop()
    {
        var handle = new System.Windows.Interop.WindowInteropHelper(this).Handle;
        return handle != IntPtr.Zero && GetForegroundWindow() == handle;
    }

    private void ToggleWindowVisibility()
    {
        if (IsVisible && WindowState != WindowState.Minimized)
        {
            if (IsWindowOnTop())
            {
                SetUiPollingActive(false);
                Hide();
                return;
            }
        }

        ShowWindowFromTray();
    }

    private void InstallLockKeyHook()
    {
        if (_keyboardHookHandle != IntPtr.Zero) return;
        _keyboardHookProc = KeyboardHookCallback;
        using var process = Process.GetCurrentProcess();
        using var module = process.MainModule;
        var moduleHandle = GetModuleHandleW(module?.ModuleName);
        _keyboardHookHandle = SetWindowsHookExW(WhKeyboardLl, _keyboardHookProc, moduleHandle, 0);
    }

    private IntPtr KeyboardHookCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0 && (wParam == (IntPtr)WmKeyUp || wParam == (IntPtr)WmSysKeyUp))
        {
            var vkCode = Marshal.ReadInt32(lParam);
            if (vkCode is VkCapital or VkNumLock or VkScroll)
            {
                Dispatcher.BeginInvoke(() =>
                {
                    UpdateLockKeyIndicators(force: true);
                    var (icon, label, active) = vkCode switch
                    {
                        VkNumLock => ("🔢", "Num Lock", IsKeyToggled(VkNumLock)),
                        VkScroll => ("📜", "Scr Lock", IsKeyToggled(VkScroll)),
                        _ => ("🔠", "Caps Lock", IsKeyToggled(VkCapital))
                    };
                    ShowOsd(icon, $"{label} {(active ? "On" : "Off")}");
                });
            }
        }

        return CallNextHookEx(_keyboardHookHandle, nCode, wParam, lParam);
    }

    private void ShowEffectOsd(string effect)
    {
        var (icon, name) = effect switch
        {
            "screen_sync" => ("📺", "Screen Sync"),
            "screen_sweep" => ("↔", "Screen Sweep"),
            "wave_rgb" => ("🌈", "RGB Wave"),
            "breathing" => ("💨", "Breathing"),
            "fire" => ("🔥", "Fire"),
            "ocean" => ("🌊", "Ocean"),
            "random_flash" => ("✨", "Random Flash"),
            _ => ("⬛", "Static")
        };
        ShowOsd(icon, name);
    }

    private void ShowOsd(string icon, string text, int? percent = null)
    {
        _osdWindow ??= new OsdWindow();
        var accentColor = System.Windows.Media.Color.FromRgb(_state.AccentR, _state.AccentG, _state.AccentB);
        _osdWindow.ShowOsd(icon, text, percent, accentColor);
    }

    protected override void OnClosed(EventArgs e)
    {
        _osdWindow?.ShutdownOsd();
        _osdWindow = null;
        Program.StopShowWindowListener();
        AudioRouterClient.Shutdown();
        RgbEngineClient.Shutdown();
        if (_state.BlueLightFilter > 0)
            ApplyBlueLightGamma(0);
        if (_state.FanMode == 6)
            _pipe.Send(new { cmd = "SET_FAN_AUTO_DUTY" });
        if (_keyboardHookHandle != IntPtr.Zero)
        {
            UnhookWindowsHookEx(_keyboardHookHandle);
            _keyboardHookHandle = IntPtr.Zero;
        }
        _keyboardHookProc = null;
        _fnHotkeyTimer.Stop();
        AcpiHotkeyListener.EventReceived -= OnAcpiHotkeyEvent;
        AcpiHotkeyListener.Shutdown();
        SystemEvents.PowerModeChanged -= SystemPowerModeChanged;
        _effectTimer.Stop();
        _connectionTimer.Stop();
        _systemTelemetryTimer.Stop();
        _rgbSyncTimer.Stop();
        _saveTimer.Stop();
        _batteryApplyTimer.Stop();
        AppStateStore.SaveLastState(_state);
        AppStateStore.UpdateSettings(_state);
        SystemEvents.UserPreferenceChanged -= SystemThemePreferenceChanged;
        lock (_captureLock)
        {
            DisposeCaptureSurface();
        }
        _trayIcon?.Dispose();
        _trayAppIcon?.Dispose();
        _pipe.Dispose();
        SystemTelemetry.Shutdown();
        base.OnClosed(e);
    }
}
