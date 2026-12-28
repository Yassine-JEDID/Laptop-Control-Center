using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;

namespace ControlCenter.App;

internal static class Program
{
    private const int SwRestore = 9;

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindowW(string? lpClassName, string lpWindowName);

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hWnd);

    [STAThread]
    public static int Main(string[] args)
    {
        using var singleInstanceMutex = new Mutex(true, "ControlCenter_SingleInstance", out var isOwner);
        if (!isOwner)
        {
            var existingWindow = FindWindowW(null, "Control Center");
            if (existingWindow != IntPtr.Zero)
            {
                ShowWindow(existingWindow, SwRestore);
                SetForegroundWindow(existingWindow);
            }
            return 0;
        }

        CpuEfficiency.ApplyToCurrentProcess();

        var logFolder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
            "ControlCenter");
        try
        {
            Directory.CreateDirectory(logFolder);
            File.AppendAllText(
                Path.Combine(logFolder, "startup.log"),
                $"{DateTime.Now:O} Program.Main starting{Environment.NewLine}");

            var app = new App();
            var window = new MainWindow();
            app.MainWindow = window;

            var startInTray = args.Any(arg => string.Equals(arg, "--tray", StringComparison.OrdinalIgnoreCase));
            if (startInTray)
            {
                new System.Windows.Interop.WindowInteropHelper(window).EnsureHandle();
                app.Run();
                return 0;
            }

            app.Run(window);
            return 0;
        }
        catch (Exception ex)
        {
            try
            {
                Directory.CreateDirectory(logFolder);
                File.AppendAllText(
                    Path.Combine(logFolder, "startup.log"),
                    $"{DateTime.Now:O} Program.Main exception: {ex}{Environment.NewLine}");
            }
            catch
            {
            }
            return 1;
        }
    }
}
