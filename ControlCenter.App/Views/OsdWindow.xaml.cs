using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace ControlCenter.App;

public partial class OsdWindow : Window
{
    private const int GwlExStyle = -20;
    private const int WsExTransparent = 0x00000020;
    private const int WsExToolWindow = 0x00000080;
    private const int WsExNoActivate = 0x08000000;
    private const double MaxOpacity = 0.94;

    private readonly DispatcherTimer _holdTimer;
    private readonly DispatcherTimer _fadeTimer;

    public OsdWindow()
    {
        InitializeComponent();
        _fadeTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(25) };
        _fadeTimer.Tick += (_, _) =>
        {
            Opacity = Math.Max(0, Opacity - 0.08);
            if (Opacity <= 0)
            {
                _fadeTimer.Stop();
                Hide();
            }
        };
        _holdTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1400) };
        _holdTimer.Tick += (_, _) =>
        {
            _holdTimer.Stop();
            _fadeTimer.Start();
        };
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        var handle = new WindowInteropHelper(this).Handle;
        var exStyle = GetWindowLong(handle, GwlExStyle);
        SetWindowLong(handle, GwlExStyle, exStyle | WsExTransparent | WsExToolWindow | WsExNoActivate);
    }

    public void ShowOsd(string icon, string text, int? percent = null, System.Windows.Media.Color? accent = null)
    {
        IconText.Text = icon;
        LabelText.Text = text;
        if (percent.HasValue)
        {
            var clamped = Math.Clamp(percent.Value, 0, 100);
            LevelBar.Value = clamped;
            if (accent.HasValue)
                LevelBar.Foreground = new SolidColorBrush(accent.Value);
            PercentText.Text = $"{clamped}%";
            LabelText.FontSize = 15;
            BarPanel.Visibility = Visibility.Visible;
        }
        else
        {
            LabelText.FontSize = 17;
            BarPanel.Visibility = Visibility.Collapsed;
        }

        _fadeTimer.Stop();
        Opacity = MaxOpacity;
        if (!IsVisible)
            Show();
        UpdateLayout();
        PositionOnCursorMonitor();

        _holdTimer.Stop();
        _holdTimer.Start();
    }

    private void PositionOnCursorMonitor()
    {
        var screen = System.Windows.Forms.Screen.FromPoint(System.Windows.Forms.Cursor.Position);
        var dpi = VisualTreeHelper.GetDpi(this);
        var wa = screen.WorkingArea;
        var leftDip = wa.Left / dpi.DpiScaleX;
        var widthDip = wa.Width / dpi.DpiScaleX;
        var bottomDip = wa.Bottom / dpi.DpiScaleY;

        var width = ActualWidth > 0 ? ActualWidth : DesiredSize.Width;
        var height = ActualHeight > 0 ? ActualHeight : DesiredSize.Height;
        Left = leftDip + (widthDip - width) / 2.0;
        Top = bottomDip - height - 76;
    }

    public void ShutdownOsd()
    {
        _holdTimer.Stop();
        _fadeTimer.Stop();
        Close();
    }

    [DllImport("user32.dll")]
    private static extern int GetWindowLong(IntPtr hWnd, int nIndex);

    [DllImport("user32.dll")]
    private static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
}
