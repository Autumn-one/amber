using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace Amber.ReleaseManager;

public partial class MainWindow : Window
{
    private static readonly Regex RepositoryPattern = new(
        @"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", RegexOptions.Compiled);

    private readonly ObservableCollection<ReleaseListItem> _releases = [];
    private GitHubReleaseService? _github;
    private ReleasePublisher? _publisher;
    private bool _busy;

    public MainWindow()
    {
        InitializeComponent();
        ReleaseGrid.ItemsSource = _releases;
        LoadSettings();
        AppendLog($"配置文件: {SettingsStore.SettingsPath}");
    }

    private void LoadSettings()
    {
        var settings = SettingsStore.Load();
        RepositoryBox.Text = settings.Repository;
        ProjectDirectoryBox.Text = settings.ProjectDirectory;
        InstallerPathBox.Text = settings.InstallerPath;
        NpmPackageBox.Text = settings.NpmPackage;
        PollSecondsBox.Text = settings.PollSeconds.ToString();
        MirrorsBox.Text = settings.Mirrors;
        SignerThumbprintBox.Text = settings.SignerThumbprint;
        TelemetryEnabledCheck.IsChecked = settings.TelemetryEnabled;
        TelemetryServerUrlBox.Text = settings.TelemetryServerUrl;
        TelemetryFingerprintBox.Text = settings.TelemetryTlsSha256;
        TelemetryTokenBox.Password = CredentialStore.LoadTelemetryIngestToken();
        RememberTokenCheck.IsChecked = settings.SaveToken;
        SelectComboValue(ChannelBox, settings.Channel);
        TokenBox.Password = settings.SaveToken ? CredentialStore.Load() : "";
        UpdateTelemetryChannelText();
    }

    private ReleaseManagerSettings ReadSettings()
    {
        if (!int.TryParse(PollSecondsBox.Text.Trim(), out var pollSeconds))
            pollSeconds = ReleaseManagerSettings.DefaultPollSeconds;
        return new ReleaseManagerSettings
        {
            Repository = RepositoryBox.Text,
            ProjectDirectory = ProjectDirectoryBox.Text,
            InstallerPath = InstallerPathBox.Text,
            NpmPackage = NpmPackageBox.Text,
            Channel = SelectedComboValue(ChannelBox, "beta"),
            PollSeconds = pollSeconds,
            Mirrors = MirrorsBox.Text,
            SignerThumbprint = SignerThumbprintBox.Text,
            TelemetryEnabled = TelemetryEnabledCheck.IsChecked == true,
            TelemetryServerUrl = TelemetryServerUrlBox.Text,
            TelemetryTlsSha256 = TelemetryFingerprintBox.Text,
            SaveToken = RememberTokenCheck.IsChecked == true,
        };
    }

    private void SaveSettings()
    {
        var settings = ReadSettings();
        settings.NpmPackage = NpmPackagePublisher.NormalisePackageName(settings.NpmPackage);
        NpmPackageBox.Text = settings.NpmPackage;
        SettingsStore.Save(settings);
        if (settings.SaveToken) CredentialStore.Save(TokenBox.Password);
        else CredentialStore.Delete();
        CredentialStore.SaveTelemetryIngestToken(TelemetryTokenBox.Password);
        AppendLog("本地配置已保存");
    }

    private void SaveSettings_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            SaveSettings();
            ConnectionStatus.Text = "配置已保存";
        }
        catch (Exception error)
        {
            ShowError(error);
        }
    }

    private async void Connect_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("连接 GitHub", async () =>
        {
            InvalidateConnection("正在连接...");
            GitHubReleaseService? candidate = null;
            try
            {
                SaveSettings();
                var repository = RepositoryBinding.Normalise(RepositoryBox.Text);
                if (!RepositoryPattern.IsMatch(repository) || repository.Contains(".."))
                    throw new InvalidOperationException("GitHub 仓库必须使用 owner/repo 格式");
                if (string.IsNullOrWhiteSpace(TokenBox.Password))
                    throw new InvalidOperationException("请填写 GitHub PAT");

                candidate = new GitHubReleaseService(repository, TokenBox.Password);
                var info = await candidate.GetRepositoryAsync();
                if (info.IsPrivate)
                    throw new InvalidOperationException("自动更新要求公开 GitHub 仓库，私有 Release 无法供无凭据客户端读取");
                if (info.Permissions is { Push: false })
                    throw new InvalidOperationException("当前 PAT 没有仓库写权限");

                _github = candidate;
                _publisher = new ReleasePublisher(candidate);
                candidate = null;
                ConnectionStatus.Text = $"已连接 {info.FullName}";
                ConnectionStatus.Foreground = System.Windows.Media.Brushes.SeaGreen;
                await RefreshReleasesAsync();
            }
            catch
            {
                InvalidateConnection("连接失败，请重试");
                throw;
            }
            finally
            {
                candidate?.Dispose();
            }
        });
    }

    private void RepositoryBox_TextChanged(object sender, TextChangedEventArgs e)
    {
        if (_github is not null
            && !RepositoryBinding.Matches(_github.Repository, RepositoryBox.Text))
            InvalidateConnection("仓库已更改，请重新连接");
    }

    private void BrowseProject_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog
        {
            Title = "选择 Amber 项目目录",
            InitialDirectory = Directory.Exists(ProjectDirectoryBox.Text)
                ? ProjectDirectoryBox.Text : Environment.CurrentDirectory,
        };
        if (dialog.ShowDialog(this) == true) ProjectDirectoryBox.Text = dialog.FolderName;
    }

    private void BrowseInstaller_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFileDialog
        {
            Title = "选择 Amber 安装包",
            Filter = "Amber 安装包 (*.exe)|*.exe",
            CheckFileExists = true,
        };
        if (dialog.ShowDialog(this) == true) InstallerPathBox.Text = dialog.FileName;
    }

    private async void Build_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("构建公测包", async () =>
        {
            SaveSettings();
            var settings = ReadSettings();
            var buildScript = Path.Combine(settings.ProjectDirectory, "build.ps1");
            if (!File.Exists(buildScript)) throw new FileNotFoundException("项目目录中没有 build.ps1");
            if (!RepositoryPattern.IsMatch(settings.Repository))
                throw new InvalidOperationException("请先填写 owner/repo");
            var npmPackage = NpmPackagePublisher.NormalisePackageName(settings.NpmPackage);

            var shell = FindPowerShell();
            var start = new ProcessStartInfo
            {
                FileName = shell,
                WorkingDirectory = settings.ProjectDirectory,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };
            start.ArgumentList.Add("-NoLogo");
            start.ArgumentList.Add("-NoProfile");
            start.ArgumentList.Add("-File");
            start.ArgumentList.Add(buildScript);
            start.ArgumentList.Add("-Clean");
            start.ArgumentList.Add("-CheckTypes");
            start.ArgumentList.Add("-Installer");
            if (!string.IsNullOrWhiteSpace(settings.SignerThumbprint))
            {
                start.ArgumentList.Add("-RequireSigning");
                start.Environment["AMBER_SIGN_CERT_SHA1"] = settings.SignerThumbprint;
            }
            start.Environment["AMBER_GITHUB_REPOSITORY"] = settings.Repository;
            start.Environment["AMBER_UPDATE_CHANNEL"] = settings.Channel;
            start.Environment["AMBER_UPDATE_NPM_PACKAGE"] = npmPackage;
            start.Environment["AMBER_UPDATE_POLL_SECONDS"] = settings.PollSeconds.ToString();
            start.Environment["AMBER_UPDATE_MIRRORS"] = settings.Mirrors;

            using var process = new Process { StartInfo = start, EnableRaisingEvents = true };
            process.OutputDataReceived += (_, args) => { if (args.Data is not null) Dispatcher.Invoke(() => AppendLog(args.Data)); };
            process.ErrorDataReceived += (_, args) => { if (args.Data is not null) Dispatcher.Invoke(() => AppendLog(args.Data)); };
            if (!process.Start()) throw new InvalidOperationException("无法启动构建进程");
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            await process.WaitForExitAsync();
            if (process.ExitCode != 0) throw new InvalidOperationException($"构建失败，退出码 {process.ExitCode}");

            var identity = ReadBuildIdentity(settings.ProjectDirectory);
            VersionBox.Text = identity.Version;
            TagBox.Text = $"v{identity.Version}";
            ReleaseTitleBox.Text = $"Amber {identity.Version}";
            InstallerPathBox.Text = Path.Combine(
                settings.ProjectDirectory, "release", $"Amber-Setup-{identity.Version}.exe");
            SaveSettings();
        });
    }

    private async void Publish_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("发布版本", async () =>
        {
            var publisher = RequirePublisher();
            SaveSettings();
            var settings = ReadSettings();
            var identity = ReadBuildIdentity(settings.ProjectDirectory);
            if (identity.Dirty) throw new InvalidOperationException("构建来自 dirty 工作区，禁止发布");
            if (!identity.UpdateRepository.Equals(settings.Repository, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("安装包内的更新仓库与当前仓库不一致，请重新构建");
            if (!identity.UpdateChannel.Equals(settings.Channel, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("安装包内的更新频道与当前频道不一致，请重新构建");
            var npmPackage = NpmPackagePublisher.NormalisePackageName(settings.NpmPackage);
            if (!identity.UpdateNpmPackage.Equals(npmPackage, StringComparison.Ordinal))
                throw new InvalidOperationException("安装包内的 npm 包名与发布配置不一致，请重新构建");
            if (!identity.Version.Equals(VersionBox.Text.Trim(), StringComparison.Ordinal))
                throw new InvalidOperationException("界面版本与构建身份不一致");

            using var npmPublisher = new NpmPackagePublisher();
            var npmDistribution = await npmPublisher.PublishAndVerifyAsync(
                settings.ProjectDirectory,
                settings.Repository,
                settings.Channel,
                npmPackage,
                identity.Version,
                identity.BuildId,
                InstallerPathBox.Text.Trim());
            AppendLog($"npm 已验证 {npmDistribution.Package}@{npmDistribution.Version}");
            var published = await publisher.PublishVersionAsync(
                VersionBox.Text.Trim(),
                TagBox.Text.Trim(),
                ReleaseTitleBox.Text.Trim(),
                ReleaseNotesBox.Text,
                InstallerPathBox.Text.Trim(),
                settings.Channel,
                npmDistribution);
            AppendLog($"已发布 {published.TagName}");
            await RefreshReleasesAsync();
        });
    }

    private async void RefreshReleases_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("刷新远程版本", RefreshReleasesAsync);
    }

    private async Task RefreshReleasesAsync()
    {
        var releases = await RequireGitHub().GetReleasesAsync();
        _releases.Clear();
        foreach (var release in releases
                     .Where(item => !item.TagName.StartsWith("amber-") || !item.TagName.EndsWith("-feed"))
                     .OrderByDescending(item => item.PublishedAt ?? item.CreatedAt))
        {
            _releases.Add(new ReleaseListItem
            {
                Id = release.Id,
                Tag = release.TagName,
                Name = release.Name,
                State = release.Draft ? "草稿" : release.Prerelease ? "预发布" : "正式",
                PublishedAt = (release.PublishedAt ?? release.CreatedAt).ToLocalTime().ToString("yyyy-MM-dd HH:mm"),
                Release = release,
            });
        }
        AppendLog($"已读取 {_releases.Count} 个远程版本");
    }

    private async void DeleteRelease_Click(object sender, RoutedEventArgs e)
    {
        if (ReleaseGrid.SelectedItem is not ReleaseListItem selected)
        {
            MessageBox.Show(this, "请先选择一个版本", "Amber 发布管理器", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        if (MessageBox.Show(
                this,
                $"将删除 Release 和 tag：{selected.Tag}\n此操作不可撤销。",
                "确认删除",
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning) != MessageBoxResult.Yes) return;
        await RunOperationAsync("删除版本", async () =>
        {
            await RequirePublisher().DeleteVersionAsync(selected.Release, SelectedChannel());
            await RefreshReleasesAsync();
        });
    }

    private async void RebuildFeed_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("重建频道 feed", async () =>
        {
            await RequirePublisher().RebuildLatestFeedAsync(SelectedChannel());
            AppendLog($"{SelectedChannel()} feed 已重建");
        });
    }

    private async void LoadTelemetryConfig_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("读取远程埋点配置", async () =>
        {
            var configuration = await RequirePublisher()
                .LoadTelemetryConfigurationAsync(SelectedChannel());
            if (configuration is null)
            {
                TelemetryEnabledCheck.IsChecked = false;
                TelemetryServerUrlBox.Text = "";
                TelemetryTokenBox.Password = "";
                TelemetryFingerprintBox.Text = "";
                TelemetryStatus.Text = "未发布";
                TelemetryStatus.Foreground = System.Windows.Media.Brushes.DarkOrange;
                return;
            }

            TelemetryEnabledCheck.IsChecked = configuration.Enabled;
            TelemetryServerUrlBox.Text = configuration.ServiceUrl;
            TelemetryTokenBox.Password = configuration.IngestToken;
            TelemetryFingerprintBox.Text = configuration.TlsSha256;
            TelemetryStatus.Text = configuration.Enabled
                ? $"已启用 · {configuration.Revision}"
                : $"已停用 · {configuration.Revision}";
            TelemetryStatus.Foreground = configuration.Enabled
                ? System.Windows.Media.Brushes.SeaGreen
                : System.Windows.Media.Brushes.DarkOrange;
            AppendLog($"已读取 {SelectedChannel()} 埋点配置，enabled={configuration.Enabled}");
        });
    }

    private async void PublishTelemetryConfig_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("发布埋点配置", async () =>
        {
            var configuration = await RequirePublisher().PublishTelemetryConfigurationAsync(
                SelectedChannel(),
                TelemetryEnabledCheck.IsChecked == true,
                TelemetryServerUrlBox.Text,
                TelemetryTokenBox.Password,
                TelemetryFingerprintBox.Text);
            TelemetryServerUrlBox.Text = configuration.Enabled
                ? configuration.ServiceUrl
                : TelemetryServerUrlBox.Text;
            TelemetryFingerprintBox.Text = configuration.Enabled
                ? configuration.TlsSha256
                : TelemetryFingerprintBox.Text;
            SaveSettings();
            TelemetryStatus.Text = configuration.Enabled
                ? $"已启用 · {configuration.Revision}"
                : $"已停用 · {configuration.Revision}";
            TelemetryStatus.Foreground = configuration.Enabled
                ? System.Windows.Media.Brushes.SeaGreen
                : System.Windows.Media.Brushes.DarkOrange;
            AppendLog($"已发布 {SelectedChannel()} 埋点配置，enabled={configuration.Enabled}");
        });
    }

    private async void PushMessage_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("推送消息", async () =>
        {
            if (!int.TryParse(MessageExpiryBox.Text.Trim(), out var expiry))
                throw new InvalidOperationException("消息有效小时必须是整数");
            await RequirePublisher().PushMessageAsync(
                SelectedChannel(),
                MessageTitleBox.Text,
                MessageBodyBox.Text,
                SelectedComboValue(MessageLevelBox, "info"),
                expiry);
            AppendLog("消息已写入 GitHub Release feed；客户端将在下一个轮询周期弹窗");
        });
    }

    private async void ClearMessage_Click(object sender, RoutedEventArgs e)
    {
        await RunOperationAsync("清除消息", async () =>
        {
            await RequirePublisher().ClearMessageAsync(SelectedChannel());
            AppendLog("频道消息已清除");
        });
    }

    private void ChannelBox_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        UpdateTelemetryChannelText();
        if (IsLoaded)
        {
            TelemetryStatus.Text = "未读取";
            TelemetryStatus.Foreground = System.Windows.Media.Brushes.Gray;
            AppendLog($"当前频道: {SelectedChannel()}");
        }
    }

    private void UpdateTelemetryChannelText()
    {
        if (TelemetryChannelText is not null)
            TelemetryChannelText.Text = SelectedChannel();
    }

    private string SelectedChannel() => SelectedComboValue(ChannelBox, "beta");

    private ReleasePublisher RequirePublisher()
    {
        if (_github is null || _publisher is null)
            throw new InvalidOperationException("请先连接 GitHub");
        if (!RepositoryBinding.Matches(_github.Repository, RepositoryBox.Text))
        {
            InvalidateConnection("仓库已更改，请重新连接");
            throw new InvalidOperationException("当前配置与已连接仓库不一致，请重新连接 GitHub");
        }
        return _publisher;
    }

    private GitHubReleaseService RequireGitHub()
    {
        _ = RequirePublisher();
        return _github!;
    }

    private void InvalidateConnection(string status)
    {
        _publisher = null;
        _github?.Dispose();
        _github = null;
        _releases.Clear();
        ConnectionStatus.Text = status;
        ConnectionStatus.Foreground = System.Windows.Media.Brushes.DarkOrange;
    }

    private static BuildIdentity ReadBuildIdentity(string projectDirectory)
    {
        var path = Path.Combine(projectDirectory, "dist", "_internal", "build-info.json");
        if (!File.Exists(path)) throw new FileNotFoundException("未找到 dist 构建身份，请先构建", path);
        var identity = JsonSerializer.Deserialize<BuildIdentity>(
            File.ReadAllText(path), new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        return identity ?? throw new InvalidOperationException("构建身份文件无效");
    }

    private static string FindPowerShell()
    {
        foreach (var name in new[] { "pwsh.exe", "powershell.exe" })
        {
            var path = Environment.GetEnvironmentVariable("PATH")?.Split(Path.PathSeparator)
                .Select(directory => Path.Combine(directory, name))
                .FirstOrDefault(File.Exists);
            if (path is not null) return path;
        }
        throw new FileNotFoundException("未找到 PowerShell");
    }

    private async Task RunOperationAsync(string label, Func<Task> operation)
    {
        if (_busy) return;
        _busy = true;
        MainTabs.IsEnabled = false;
        AppendLog($"[{DateTime.Now:HH:mm:ss}] {label}...");
        try
        {
            await operation();
            AppendLog($"[{DateTime.Now:HH:mm:ss}] {label}完成");
        }
        catch (Exception error)
        {
            ShowError(error);
        }
        finally
        {
            MainTabs.IsEnabled = true;
            _busy = false;
        }
    }

    private void ShowError(Exception error)
    {
        AppendLog($"错误: {error.Message}");
        MessageBox.Show(this, error.Message, "操作失败", MessageBoxButton.OK, MessageBoxImage.Error);
    }

    private void AppendLog(string line)
    {
        LogBox.AppendText(line + Environment.NewLine);
        LogBox.ScrollToEnd();
    }

    private static string SelectedComboValue(ComboBox comboBox, string fallback)
    {
        return (comboBox.SelectedItem as ComboBoxItem)?.Content?.ToString() ?? fallback;
    }

    private static void SelectComboValue(ComboBox comboBox, string value)
    {
        foreach (var item in comboBox.Items.OfType<ComboBoxItem>())
        {
            if (string.Equals(item.Content?.ToString(), value, StringComparison.OrdinalIgnoreCase))
            {
                comboBox.SelectedItem = item;
                return;
            }
        }
    }

    protected override void OnClosed(EventArgs e)
    {
        try { SettingsStore.Save(ReadSettings()); } catch { }
        try { CredentialStore.SaveTelemetryIngestToken(TelemetryTokenBox.Password); } catch { }
        _github?.Dispose();
        base.OnClosed(e);
    }
}
