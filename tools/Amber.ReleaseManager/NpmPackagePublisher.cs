using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Amber.ReleaseManager;

public sealed class PreparedNpmPackage
{
    public string DirectoryPath { get; init; } = "";
    public NpmDistribution Distribution { get; init; } = new();
    public NpmUpdateManifest Manifest { get; init; } = new();
}

public sealed class NpmPackagePublisher : IDisposable
{
    private const string RegistryOrigin = "https://registry.npmjs.org";
    private const string UnpkgOrigin = "https://unpkg.com";
    // npm may acknowledge a publish several minutes before the version is queryable.
    private const int RegistryVisibilityAttempts = 120;
    private const int CdnVerificationAttempts = 90;
    private static readonly TimeSpan VisibilityRetryDelay = TimeSpan.FromSeconds(5);
    private static readonly Regex PackagePattern = new(
        @"^[a-z0-9][a-z0-9._-]{0,213}$", RegexOptions.Compiled);
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        WriteIndented = true,
    };

    private readonly HttpClient _http;
    private readonly bool _ownsHttpClient;

    public NpmPackagePublisher(HttpClient? httpClient = null)
    {
        _ownsHttpClient = httpClient is null;
        _http = httpClient ?? new HttpClient { Timeout = TimeSpan.FromMinutes(3) };
        if (!_http.DefaultRequestHeaders.UserAgent.Any())
            _http.DefaultRequestHeaders.UserAgent.ParseAdd("Amber-ReleaseManager/1");
    }

    public static string NormalisePackageName(string value)
    {
        var package = (value ?? "").Trim().ToLowerInvariant();
        if (!PackagePattern.IsMatch(package))
            throw new ArgumentException("npm 包名必须是有效的非作用域小写包名");
        return package;
    }

    public static string TagForChannel(string channel) =>
        channel.Trim().Equals("stable", StringComparison.OrdinalIgnoreCase)
            ? "latest"
            : "beta";

    public static string UnpkgInstallerUrl(
        string package,
        string version,
        string installerName) =>
        $"{UnpkgOrigin}/{NormalisePackageName(package)}@{version}/{installerName}";

    public static PreparedNpmPackage PreparePackage(
        string projectDirectory,
        string repository,
        string channel,
        string package,
        string version,
        string buildId,
        string installerPath)
    {
        package = NormalisePackageName(package);
        if (!SemVersion.TryParse(version, out _))
            throw new ArgumentException("npm 包版本必须符合 Amber SemVer");
        var installer = new FileInfo(installerPath);
        var expectedName = $"Amber-Setup-{version}.exe";
        if (!installer.Exists)
            throw new FileNotFoundException("npm 安装包不存在", installerPath);
        if (!installer.Name.Equals(expectedName, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException($"npm 安装包文件名必须是 {expectedName}");

        var projectRoot = Path.GetFullPath(projectDirectory);
        var npmRoot = Path.GetFullPath(Path.Combine(projectRoot, "release", "npm"));
        var staging = Path.GetFullPath(Path.Combine(npmRoot, package));
        var requiredPrefix = npmRoot.TrimEnd(Path.DirectorySeparatorChar)
            + Path.DirectorySeparatorChar;
        if (!staging.StartsWith(requiredPrefix, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("npm 暂存目录超出 release/npm");
        if (Directory.Exists(staging)) Directory.Delete(staging, recursive: true);
        Directory.CreateDirectory(staging);

        var digest = ComputeSha256(installer.FullName);
        var distribution = new NpmDistribution
        {
            Package = package,
            Version = version,
            Url = UnpkgInstallerUrl(package, version, installer.Name),
        };
        var manifest = new NpmUpdateManifest
        {
            Schema = 1,
            App = "Amber",
            Platform = "win-x64",
            Version = version,
            BuildId = buildId,
            File = installer.Name,
            Size = installer.Length,
            Sha256 = digest,
            SourceRelease = $"https://github.com/{repository}/releases/tag/v{version}",
            NpmPackage = package,
            NpmVersion = version,
        };
        var packageJson = new
        {
            name = package,
            version,
            description = "Amber Windows installer distribution package",
            license = "UNLICENSED",
            repository = new
            {
                type = "git",
                url = $"git+https://github.com/{repository}.git",
            },
            homepage = manifest.SourceRelease,
            keywords = new[] { "amber", "espanso", "windows", "installer" },
            files = new[] { installer.Name, "manifest.json" },
            publishConfig = new
            {
                access = "public",
                registry = RegistryOrigin + "/",
                tag = TagForChannel(channel),
            },
        };
        File.WriteAllText(
            Path.Combine(staging, "package.json"),
            JsonSerializer.Serialize(packageJson, JsonOptions) + Environment.NewLine,
            new UTF8Encoding(false));
        File.WriteAllText(
            Path.Combine(staging, "manifest.json"),
            JsonSerializer.Serialize(manifest, JsonOptions) + Environment.NewLine,
            new UTF8Encoding(false));
        File.WriteAllText(
            Path.Combine(staging, "README.md"),
            $"# Amber Windows Updates{Environment.NewLine}{Environment.NewLine}" +
            $"Amber {version} verified Windows installer.{Environment.NewLine}",
            new UTF8Encoding(false));
        File.Copy(installer.FullName, Path.Combine(staging, installer.Name), overwrite: true);
        return new PreparedNpmPackage
        {
            DirectoryPath = staging,
            Distribution = distribution,
            Manifest = manifest,
        };
    }

    public async Task<NpmDistribution> PublishAndVerifyAsync(
        string projectDirectory,
        string repository,
        string channel,
        string package,
        string version,
        string buildId,
        string installerPath,
        CancellationToken cancellationToken = default)
    {
        var prepared = PreparePackage(
            projectDirectory,
            repository,
            channel,
            package,
            version,
            buildId,
            installerPath);
        if (!await VersionExistsAsync(
                prepared.Distribution.Package,
                prepared.Distribution.Version,
                cancellationToken))
        {
            try
            {
                await RunNpmPublishAsync(
                    prepared.DirectoryPath,
                    TagForChannel(channel),
                    cancellationToken);
            }
            catch
            {
                if (!await VersionExistsAsync(
                        prepared.Distribution.Package,
                        prepared.Distribution.Version,
                        cancellationToken))
                    throw;
            }
            await WaitForVersionAsync(
                prepared.Distribution.Package,
                prepared.Distribution.Version,
                cancellationToken);
        }
        await VerifyWithRetryAsync(prepared, cancellationToken);
        return prepared.Distribution;
    }

    private async Task<bool> VersionExistsAsync(
        string package,
        string version,
        CancellationToken cancellationToken)
    {
        using var response = await _http.GetAsync(
            $"{RegistryOrigin}/{package}/{version}", cancellationToken);
        if (response.StatusCode == HttpStatusCode.NotFound) return false;
        response.EnsureSuccessStatusCode();
        return true;
    }

    private async Task WaitForVersionAsync(
        string package,
        string version,
        CancellationToken cancellationToken)
    {
        Exception? lastError = null;
        for (var attempt = 1; attempt <= RegistryVisibilityAttempts; attempt++)
        {
            try
            {
                if (await VersionExistsAsync(package, version, cancellationToken)) return;
                lastError = new InvalidOperationException("npm registry 尚未显示新版本");
            }
            catch (Exception error) when (error is not OperationCanceledException)
            {
                lastError = error;
            }
            if (attempt < RegistryVisibilityAttempts)
                await Task.Delay(VisibilityRetryDelay, cancellationToken);
        }
        throw new InvalidOperationException(
            $"npm 发布已接受，但 registry 未在限时内显示 {package}@{version}: " +
            lastError?.Message,
            lastError);
    }

    private static async Task RunNpmPublishAsync(
        string workingDirectory,
        string tag,
        CancellationToken cancellationToken)
    {
        var start = new ProcessStartInfo
        {
            FileName = Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe",
            WorkingDirectory = workingDirectory,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
        };
        start.ArgumentList.Add("/d");
        start.ArgumentList.Add("/s");
        start.ArgumentList.Add("/c");
        start.ArgumentList.Add($"npm publish --access public --tag {tag} --json");
        start.Environment["NPM_CONFIG_REGISTRY"] = RegistryOrigin + "/";

        using var process = new Process { StartInfo = start };
        if (!process.Start()) throw new InvalidOperationException("无法启动 npm publish");
        var stdoutTask = process.StandardOutput.ReadToEndAsync(cancellationToken);
        var stderrTask = process.StandardError.ReadToEndAsync(cancellationToken);
        try
        {
            await process.WaitForExitAsync(cancellationToken);
        }
        catch (OperationCanceledException)
        {
            if (!process.HasExited) process.Kill(entireProcessTree: true);
            throw;
        }
        var stdout = await stdoutTask;
        var stderr = await stderrTask;
        if (process.ExitCode != 0)
        {
            var detail = string.IsNullOrWhiteSpace(stderr) ? stdout : stderr;
            detail = detail.Trim();
            if (detail.Length > 1200) detail = detail[^1200..];
            throw new InvalidOperationException(
                $"npm publish 失败（退出码 {process.ExitCode}）: {detail}");
        }
    }

    private async Task VerifyWithRetryAsync(
        PreparedNpmPackage prepared,
        CancellationToken cancellationToken)
    {
        Exception? lastError = null;
        for (var attempt = 1; attempt <= CdnVerificationAttempts; attempt++)
        {
            try
            {
                await VerifyManifestAsync(prepared, cancellationToken);
                await VerifyInstallerAsync(prepared, cancellationToken);
                return;
            }
            catch (Exception error) when (error is not OperationCanceledException)
            {
                lastError = error;
                if (attempt == CdnVerificationAttempts) break;
                await Task.Delay(VisibilityRetryDelay, cancellationToken);
            }
        }
        throw new InvalidOperationException(
            $"npm CDN 发布后验证失败: {lastError?.Message}", lastError);
    }

    private async Task VerifyManifestAsync(
        PreparedNpmPackage prepared,
        CancellationToken cancellationToken)
    {
        var url = $"{UnpkgOrigin}/{prepared.Distribution.Package}@" +
            $"{prepared.Distribution.Version}/manifest.json";
        using var response = await _http.GetAsync(url, cancellationToken);
        response.EnsureSuccessStatusCode();
        RequireUnpkgResponse(response);
        var content = await response.Content.ReadAsStringAsync(cancellationToken);
        if (content.Length > 64 * 1024)
            throw new InvalidOperationException("npm manifest 超过大小限制");
        var manifest = JsonSerializer.Deserialize<NpmUpdateManifest>(content, JsonOptions)
            ?? throw new InvalidOperationException("npm manifest JSON 无效");
        var expected = prepared.Manifest;
        if (manifest.Schema != 1
            || manifest.App != "Amber"
            || manifest.Platform != "win-x64"
            || manifest.Version != expected.Version
            || manifest.BuildId != expected.BuildId
            || manifest.File != expected.File
            || manifest.Size != expected.Size
            || !manifest.Sha256.Equals(expected.Sha256, StringComparison.OrdinalIgnoreCase)
            || manifest.SourceRelease != expected.SourceRelease
            || manifest.NpmPackage != expected.NpmPackage
            || manifest.NpmVersion != expected.NpmVersion)
            throw new InvalidOperationException("npm manifest 与当前构建不一致");
    }

    private async Task VerifyInstallerAsync(
        PreparedNpmPackage prepared,
        CancellationToken cancellationToken)
    {
        using var response = await _http.GetAsync(
            prepared.Distribution.Url,
            HttpCompletionOption.ResponseHeadersRead,
            cancellationToken);
        response.EnsureSuccessStatusCode();
        RequireUnpkgResponse(response);
        if (response.Content.Headers.ContentLength != prepared.Manifest.Size)
            throw new InvalidOperationException("npm 安装包公开大小不一致");
        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        var digest = Convert.ToHexString(
            await SHA256.HashDataAsync(stream, cancellationToken)).ToLowerInvariant();
        if (!digest.Equals(prepared.Manifest.Sha256, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("npm 安装包公开 SHA-256 不一致");
    }

    private static void RequireUnpkgResponse(HttpResponseMessage response)
    {
        var uri = response.RequestMessage?.RequestUri;
        if (uri is null
            || uri.Scheme != Uri.UriSchemeHttps
            || !uri.Host.Equals("unpkg.com", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("npm CDN 重定向目标不安全");
    }

    private static string ComputeSha256(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
    }

    public void Dispose()
    {
        if (_ownsHttpClient) _http.Dispose();
    }
}
