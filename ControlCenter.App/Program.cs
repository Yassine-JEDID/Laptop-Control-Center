using System;
using System.IO;
using System.Threading;

namespace ControlCenter.App;

internal static class Program
{
    [STAThread]
    public static int Main()
    {
        using var instance = new Mutex(true, "ControlCenter_CSharp_SingleInstance", out var isNewInstance);
        if (!isNewInstance)
            return 0;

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
