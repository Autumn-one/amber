using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace Amber.ReleaseManager;

public static class SettingsStore
{
    public const string SettingsFileName = "release-manager-settings.json";
    private const string ProjectRootEnvironmentVariable = "AMBER_PROJECT_ROOT";
    private const string ProjectMarkerFileName = "release-manager.bat";

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    public static string DirectoryPath => ProjectRootPath;

    public static string ProjectRootPath => ResolveProjectRoot();

    public static string SettingsPath => Path.Combine(DirectoryPath, SettingsFileName);

    public static string LegacySettingsPath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
        "Amber", "ReleaseManager", "settings.json");

    public static ReleaseManagerSettings Load() => LoadWithMigration(
        SettingsPath,
        LegacySettingsPath);

    internal static ReleaseManagerSettings LoadWithMigration(
        string settingsPath,
        string legacySettingsPath)
    {
        if (TryLoadFrom(settingsPath, out var settings)) return settings;
        if (File.Exists(settingsPath)
            || !TryLoadFrom(legacySettingsPath, out var legacySettings))
            return new ReleaseManagerSettings();

        try
        {
            SaveTo(settingsPath, legacySettings);
            File.Delete(legacySettingsPath);
        }
        catch (Exception error) when (
            error is IOException or UnauthorizedAccessException)
        {
            // Keep using the loaded legacy values when migration cannot be persisted.
        }
        return legacySettings;
    }

    public static ReleaseManagerSettings LoadFrom(string path) =>
        TryLoadFrom(path, out var settings) ? settings : new ReleaseManagerSettings();

    private static bool TryLoadFrom(string path, out ReleaseManagerSettings settings)
    {
        settings = new ReleaseManagerSettings();
        try
        {
            if (!File.Exists(path)) return false;
            var loaded = JsonSerializer.Deserialize<ReleaseManagerSettings>(
                File.ReadAllText(path, Encoding.UTF8), JsonOptions);
            if (loaded is null) return false;
            settings = Normalise(loaded);
            return true;
        }
        catch (Exception error) when (
            error is JsonException or IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    public static void Save(ReleaseManagerSettings settings) => SaveTo(SettingsPath, settings);

    public static void SaveTo(string path, ReleaseManagerSettings settings)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)
            ?? throw new InvalidOperationException("配置路径缺少父目录"));
        var normalised = Normalise(settings);
        var temporary = path + ".tmp";
        File.WriteAllText(
            temporary,
            JsonSerializer.Serialize(normalised, JsonOptions) + Environment.NewLine,
            new UTF8Encoding(false));
        File.Move(temporary, path, true);
    }

    private static ReleaseManagerSettings Normalise(ReleaseManagerSettings settings)
    {
        settings.Repository = settings.Repository.Trim().Trim('/');
        settings.ProjectDirectory = settings.ProjectDirectory.Trim();
        settings.InstallerPath = settings.InstallerPath.Trim();
        settings.Channel = settings.Channel.Trim().ToLowerInvariant() is "stable" ? "stable" : "beta";
        settings.NpmPackage = (settings.NpmPackage ?? ReleaseManagerSettings.DefaultNpmPackage)
            .Trim().ToLowerInvariant();
        settings.PollSeconds = Math.Clamp(settings.PollSeconds, 10, 3600);
        settings.Mirrors = settings.Mirrors.Trim();
        settings.SignerThumbprint = settings.SignerThumbprint.Replace(" ", "").Trim().ToUpperInvariant();
        settings.TelemetryServerUrl = settings.TelemetryServerUrl.Trim().TrimEnd('/');
        settings.TelemetryTlsSha256 = settings.TelemetryTlsSha256
            .Replace(":", "").Replace(" ", "").Trim().ToLowerInvariant();
        return settings;
    }

    internal static string? FindProjectRoot(string startPath)
    {
        if (string.IsNullOrWhiteSpace(startPath)) return null;
        DirectoryInfo? directory;
        try
        {
            directory = new DirectoryInfo(Path.GetFullPath(startPath));
        }
        catch (Exception error) when (
            error is ArgumentException or IOException or NotSupportedException)
        {
            return null;
        }

        while (directory is not null)
        {
            if (IsProjectRoot(directory.FullName)) return directory.FullName;
            directory = directory.Parent;
        }
        return null;
    }

    private static string ResolveProjectRoot()
    {
        var configuredRoot = Environment.GetEnvironmentVariable(ProjectRootEnvironmentVariable);
        if (!string.IsNullOrWhiteSpace(configuredRoot))
        {
            var fullPath = Path.GetFullPath(configuredRoot);
            if (IsProjectRoot(fullPath)) return fullPath;
            throw new InvalidOperationException(
                $"{ProjectRootEnvironmentVariable} 不是 Amber 项目根目录: {fullPath}");
        }

        foreach (var startPath in new[] { AppContext.BaseDirectory, Environment.CurrentDirectory })
        {
            var projectRoot = FindProjectRoot(startPath);
            if (projectRoot is not null) return projectRoot;
        }
        throw new InvalidOperationException("无法定位 Amber 项目根目录");
    }

    private static bool IsProjectRoot(string path) =>
        File.Exists(Path.Combine(path, ProjectMarkerFileName))
        && File.Exists(Path.Combine(
            path,
            "tools",
            "Amber.ReleaseManager",
            "Amber.ReleaseManager.csproj"));
}

public static class CredentialStore
{
    internal const int MaximumCredentialBlobBytes = 2560;
    private const uint CredTypeGeneric = 1;
    private const uint CredPersistLocalMachine = 2;
    private const string DefaultTargetName = "Amber.ReleaseManager.GitHubToken";
    private const string TelemetryTargetName = "Amber.ReleaseManager.TelemetryIngestToken";

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct NativeCredential
    {
        public uint Flags;
        public uint Type;
        [MarshalAs(UnmanagedType.LPWStr)] public string TargetName;
        [MarshalAs(UnmanagedType.LPWStr)] public string? Comment;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public uint Persist;
        public uint AttributeCount;
        public IntPtr Attributes;
        [MarshalAs(UnmanagedType.LPWStr)] public string? TargetAlias;
        [MarshalAs(UnmanagedType.LPWStr)] public string UserName;
    }

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredWriteW(ref NativeCredential credential, uint flags);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredReadW(
        string target, uint type, uint flags, out IntPtr credential);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredDeleteW(string target, uint type, uint flags);

    [DllImport("advapi32.dll")]
    private static extern void CredFree(IntPtr buffer);

    public static void Save(string token) => SaveForTarget(DefaultTargetName, token);

    public static void SaveForTarget(string targetName, string token)
    {
        token = token.Trim();
        if (string.IsNullOrEmpty(token))
        {
            DeleteForTarget(targetName);
            return;
        }

        ValidateCredentialLength(token);
        var bytes = Encoding.UTF8.GetBytes(token);
        var blob = Marshal.AllocCoTaskMem(bytes.Length);
        try
        {
            Marshal.Copy(bytes, 0, blob, bytes.Length);
            var credential = new NativeCredential
            {
                Type = CredTypeGeneric,
                TargetName = targetName,
                Comment = targetName == TelemetryTargetName
                    ? "Amber telemetry ingest token"
                    : "Amber Release Manager GitHub PAT",
                CredentialBlobSize = (uint)bytes.Length,
                CredentialBlob = blob,
                Persist = CredPersistLocalMachine,
                UserName = Environment.UserName,
            };
            if (!CredWriteW(ref credential, 0))
            {
                throw new InvalidOperationException(
                    $"无法保存 GitHub PAT，Win32 错误 {Marshal.GetLastWin32Error()}");
            }
        }
        finally
        {
            var zeroes = new byte[bytes.Length];
            Marshal.Copy(zeroes, 0, blob, zeroes.Length);
            for (var index = 0; index < bytes.Length; index++) bytes[index] = 0;
            Marshal.FreeCoTaskMem(blob);
        }
    }

    internal static void ValidateCredentialLength(string token)
    {
        if (Encoding.UTF8.GetByteCount(token) > MaximumCredentialBlobBytes)
            throw new ArgumentException($"凭据不能超过 {MaximumCredentialBlobBytes} 个 UTF-8 字节");
    }

    public static string Load() => LoadForTarget(DefaultTargetName);

    public static void SaveTelemetryIngestToken(string token) =>
        SaveForTarget(TelemetryTargetName, token);

    public static string LoadTelemetryIngestToken() => LoadForTarget(TelemetryTargetName);

    public static void DeleteTelemetryIngestToken() => DeleteForTarget(TelemetryTargetName);

    public static string LoadForTarget(string targetName)
    {
        if (!CredReadW(targetName, CredTypeGeneric, 0, out var pointer)) return "";
        try
        {
            var credential = Marshal.PtrToStructure<NativeCredential>(pointer);
            if (credential.CredentialBlob == IntPtr.Zero || credential.CredentialBlobSize == 0)
                return "";
            var bytes = new byte[checked((int)credential.CredentialBlobSize)];
            Marshal.Copy(credential.CredentialBlob, bytes, 0, bytes.Length);
            try
            {
                return Encoding.UTF8.GetString(bytes);
            }
            finally
            {
                Array.Clear(bytes);
            }
        }
        finally
        {
            CredFree(pointer);
        }
    }

    public static void Delete() => DeleteForTarget(DefaultTargetName);

    public static void DeleteForTarget(string targetName)
    {
        if (!CredDeleteW(targetName, CredTypeGeneric, 0))
        {
            const int ErrorNotFound = 1168;
            var error = Marshal.GetLastWin32Error();
            if (error != ErrorNotFound)
                throw new InvalidOperationException($"无法删除 GitHub PAT，Win32 错误 {error}");
        }
    }
}
