using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("ESP Staff PC Enrollment")]
[assembly: AssemblyCompany("MS Sketch")]
[assembly: AssemblyVersion("1.0.0.0")]

internal sealed class Enrollment : Form
{
    const string Portal = "https://admin.mssketch.com/login";
    readonly FlowLayoutPanel layout = new FlowLayoutPanel();
    readonly TextBox certificate = new TextBox();
    readonly Label status = new Label();
    readonly Label address = new Label();
    readonly Button prepare, copy, save, lookup;

    Enrollment()
    {
        Text = "ESP | Staff PC enrollment";
        Font = new Font("Segoe UI", 10);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(550, 590);
        MinimumSize = new Size(460, 480);
        StartPosition = FormStartPosition.CenterScreen;
        layout.Dock = DockStyle.Fill;
        layout.AutoScroll = true;
        layout.FlowDirection = FlowDirection.TopDown;
        layout.WrapContents = false;
        layout.Padding = new Padding(20);
        Controls.Add(layout);
        Label title = Caption("Enroll this PC");
        title.Font = new Font(Font.FontFamily, 20, FontStyle.Bold);
        Caption("Windows account: " + Environment.UserName + " on " + Environment.MachineName);
        Caption("Prepare a public certificate and send it to your ESP administrator.");
        prepare = ActionButton(layout, "Prepare certificate", async delegate { await Prepare(); });
        status.AutoSize = true;
        status.MaximumSize = new Size(440, 0);
        layout.Controls.Add(status);
        certificate.Multiline = true;
        certificate.ReadOnly = true;
        certificate.AccessibleName = "Public certificate";
        certificate.ScrollBars = ScrollBars.Vertical;
        certificate.Size = new Size(390, 98);
        layout.Controls.Add(certificate);
        FlowLayoutPanel actions = new FlowLayoutPanel { AutoSize = true };
        layout.Controls.Add(actions);
        copy = ActionButton(actions, "Copy certificate", delegate {
            try { Clipboard.SetText(certificate.Text); status.Text = "Public certificate copied."; }
            catch (Exception e) { ShowError(e); }
        });
        save = ActionButton(actions, "Save PEM file", delegate { SavePem(); });
        copy.Enabled = save.Enabled = false;
        Caption("Network approval");
        Caption("Optional: ask ipify.org for your current public IP. Share the result with your administrator while connected to the network you will use.");
        lookup = ActionButton(layout, "Check public IP", async delegate { await LookupAddress(); });
        address.AutoSize = true;
        layout.Controls.Add(address);
        Caption("Once your PC and network are approved, open the staff login.");
        ActionButton(layout, "Open admin login", delegate {
            try { Process.Start(new ProcessStartInfo(Portal) { UseShellExecute = true }); }
            catch (Exception e) { ShowError(e); }
        });
    }

    Label Caption(string text)
    {
        Label label = new Label { AutoSize = true, MaximumSize = new Size(440, 0),
            Text = text, Margin = new Padding(3, 5, 3, 4) };
        layout.Controls.Add(label);
        return label;
    }

    static Button ActionButton(Control parent, string text, EventHandler handler)
    {
        Button button = new Button { Text = text, AutoSize = true, Padding = new Padding(5, 2, 5, 2) };
        parent.Controls.Add(button);
        button.Click += handler;
        return button;
    }

    static string PreparePem()
    {
        string script;
        using (var reader = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("Enrollment.ps1")))
            script = reader.ReadToEnd();
        // Only the embedded enrollment script is executed. No downloaded or user-entered commands.
        string command = "& {\n" + script + "\n} -OutputPem";
        string shell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        var start = new ProcessStartInfo(shell, "-NoLogo -NoProfile -NonInteractive -EncodedCommand " +
            Convert.ToBase64String(Encoding.Unicode.GetBytes(command))) {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        using (Process process = Process.Start(start))
        {
            var output = process.StandardOutput.ReadToEndAsync();
            var errors = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(90000)) { process.Kill(); throw new IOException("Certificate preparation timed out."); }
            if (process.ExitCode != 0)
                throw new IOException("Windows could not prepare the certificate. Check TPM availability and your organization's Windows policy.");
            string pem = output.Result.Trim();
            if (!pem.StartsWith("-----BEGIN CERTIFICATE-----") || !pem.EndsWith("-----END CERTIFICATE-----"))
                throw new IOException("Windows returned an unexpected certificate format.");
            using (var cert = new X509Certificate2(Encoding.ASCII.GetBytes(pem)))
                return pem + Environment.NewLine;
        }
    }

    async Task Prepare()
    {
        prepare.Enabled = false;
        status.Text = "Preparing your certificate...";
        try {
            certificate.Text = await Task.Run((Func<string>)PreparePem);
            copy.Enabled = save.Enabled = true;
            status.Text = "Ready to share with your administrator.";
        } catch (Exception e) { status.Text = "Enrollment could not finish."; ShowError(e); }
        finally { prepare.Enabled = true; }
    }

    void SavePem()
    {
        using (var dialog = new SaveFileDialog { Filter = "Public certificate (*.pem)|*.pem",
            FileName = "ESP-PC-" + Environment.MachineName + ".pem", DefaultExt = "pem" })
            if (dialog.ShowDialog(this) == DialogResult.OK)
                try { File.WriteAllText(dialog.FileName, certificate.Text, Encoding.ASCII); status.Text = "Public certificate saved."; }
                catch (Exception e) { ShowError(e); }
    }

    async Task LookupAddress()
    {
        lookup.Enabled = false;
        try {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            var request = WebRequest.CreateHttp("https://api64.ipify.org/");
            request.Timeout = 10000;
            string value = await Task.Run(delegate {
                using (var response = request.GetResponse())
                using (var reader = new StreamReader(response.GetResponseStream()))
                    return reader.ReadLine();
            });
            IPAddress ip;
            if (!IPAddress.TryParse(value, out ip)) throw new IOException("IP lookup returned an invalid address.");
            address.Text = "Public IP: " + ip;
        } catch (Exception e) { ShowError(e); }
        finally { lookup.Enabled = true; }
    }

    void ShowError(Exception e) { MessageBox.Show(this, e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning); }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Enrollment());
    }
}
