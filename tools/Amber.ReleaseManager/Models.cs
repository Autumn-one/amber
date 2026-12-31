using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace Amber.ReleaseManager;

public sealed class ReleaseManagerSettings
{
    public const string DefaultNpmPackage = "autumn-amber-updates";
    public const int DefaultPollSeconds = 600;

    public static readonly string DefaultMirrors = string.Join(Environment.NewLine,
    [
        "https://proxy.gitwarp.top/",
        "https://ghfast.top/",
        "https://gh-proxy.org/",
        "https://v4.gh-proxy.org/",
        "https://v6.gh-proxy.org/",
        "https://cdn.gh-proxy.org/",
        "https://gh-proxy.com/",
    ]);

    public string Repository { get; set; } = "";
    public string ProjectDirectory { get; set; } = "";
    public string InstallerPath { get; set; } = "";
    public string Channel { get; set; } = "beta";
    public string NpmPackage { get; set; } = DefaultNpmPackage;
    public int PollSeconds { get; set; } = DefaultPollSeconds;
    public string Mirrors { get; set; } = DefaultMirrors;
    public string SignerThumbprint { get; set; } = "";
    public bool TelemetryEnabled { get; set; }
    public string TelemetryServerUrl { get; set; } = "";
    public string TelemetryTlsSha256 { get; set; } = "";
    public bool SaveToken { get; set; } = true;
}

public sealed class GitHubRepository
{
    [JsonPropertyName("full_name")]
    public string FullName { get; set; } = "";

    [JsonPropertyName("private")]
    public bool IsPrivate { get; set; }

    [JsonPropertyName("size")]
    public long Size { get; set; }

    [JsonPropertyName("default_branch")]
    public string DefaultBranch { get; set; } = "";

    [JsonPropertyName("permissions")]
    public GitHubPermissions? Permissions { get; set; }
}

public sealed class GitHubPermissions
{
    [JsonPropertyName("push")]
    public bool Push { get; set; }
}

public sealed class GitHubRelease
{
    [JsonPropertyName("id")]
    public long Id { get; set; }

    [JsonPropertyName("tag_name")]
    public string TagName { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("body")]
    public string Body { get; set; } = "";

    [JsonPropertyName("draft")]
    public bool Draft { get; set; }

    [JsonPropertyName("prerelease")]
    public bool Prerelease { get; set; }

    [JsonPropertyName("created_at")]
    public DateTimeOffset CreatedAt { get; set; }

    [JsonPropertyName("published_at")]
    public DateTimeOffset? PublishedAt { get; set; }

    [JsonPropertyName("assets")]
    public List<GitHubAsset> Assets { get; set; } = [];
}

public sealed class GitHubAsset
{
    [JsonPropertyName("id")]
    public long Id { get; set; }

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("size")]
    public long Size { get; set; }

    [JsonPropertyName("browser_download_url")]
    public string BrowserDownloadUrl { get; set; } = "";
}

public sealed class ReleaseListItem
{
    public long Id { get; init; }
    public string Tag { get; init; } = "";
    public string Name { get; init; } = "";
    public string State { get; init; } = "";
    public string PublishedAt { get; init; } = "";
    public GitHubRelease Release { get; init; } = new();
}

public sealed class UpdateFeed
{
    [JsonPropertyName("schema")]
    public int Schema { get; set; } = 1;

    [JsonPropertyName("repository")]
    public string Repository { get; set; } = "";

    [JsonPropertyName("channel")]
    public string Channel { get; set; } = "beta";

    [JsonPropertyName("generated_at")]
    public string GeneratedAt { get; set; } = "";

    [JsonPropertyName("latest")]
    public UpdateRelease? Latest { get; set; }

    [JsonPropertyName("message")]
    public ReleaseMessage? Message { get; set; }
}

public sealed class VersionManifest
{
    [JsonPropertyName("schema")]
    public int Schema { get; set; } = 1;

    [JsonPropertyName("repository")]
    public string Repository { get; set; } = "";

    [JsonPropertyName("channel")]
    public string Channel { get; set; } = "beta";

    [JsonPropertyName("release")]
    public UpdateRelease Release { get; set; } = new();
}

public sealed class UpdateRelease
{
    [JsonPropertyName("version")]
    public string Version { get; set; } = "";

    [JsonPropertyName("tag")]
    public string Tag { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("notes")]
    public string Notes { get; set; } = "";

    [JsonPropertyName("published_at")]
    public string PublishedAt { get; set; } = "";

    [JsonPropertyName("installer")]
    public UpdateInstaller Installer { get; set; } = new();
}

public sealed class UpdateInstaller
{
    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("url")]
    public string Url { get; set; } = "";

    [JsonPropertyName("sha256")]
    public string Sha256 { get; set; } = "";

    [JsonPropertyName("size")]
    public long Size { get; set; }

    [JsonPropertyName("npm")]
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public NpmDistribution? Npm { get; set; }
}

public sealed class NpmDistribution
{
    [JsonPropertyName("package")]
    public string Package { get; set; } = "";

    [JsonPropertyName("version")]
    public string Version { get; set; } = "";

    [JsonPropertyName("url")]
    public string Url { get; set; } = "";
}

public sealed class NpmUpdateManifest
{
    [JsonPropertyName("schema")]
    public int Schema { get; set; }

    [JsonPropertyName("app")]
    public string App { get; set; } = "";

    [JsonPropertyName("platform")]
    public string Platform { get; set; } = "";

    [JsonPropertyName("version")]
    public string Version { get; set; } = "";

    [JsonPropertyName("build_id")]
    public string BuildId { get; set; } = "";

    [JsonPropertyName("file")]
    public string File { get; set; } = "";

    [JsonPropertyName("size")]
    public long Size { get; set; }

    [JsonPropertyName("sha256")]
    public string Sha256 { get; set; } = "";

    [JsonPropertyName("source_release")]
    public string SourceRelease { get; set; } = "";

    [JsonPropertyName("npm_package")]
    public string NpmPackage { get; set; } = "";

    [JsonPropertyName("npm_version")]
    public string NpmVersion { get; set; } = "";
}

public sealed class ReleaseMessage
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = "";

    [JsonPropertyName("title")]
    public string Title { get; set; } = "";

    [JsonPropertyName("body")]
    public string Body { get; set; } = "";

    [JsonPropertyName("level")]
    public string Level { get; set; } = "info";

    [JsonPropertyName("published_at")]
    public string PublishedAt { get; set; } = "";

    [JsonPropertyName("expires_at")]
    public string ExpiresAt { get; set; } = "";
}

public sealed class TelemetryConfiguration
{
    [JsonPropertyName("schema")]
    public int Schema { get; set; } = 2;

    [JsonPropertyName("app_id")]
    public string AppId { get; set; } = "amber";

    [JsonPropertyName("channel")]
    public string Channel { get; set; } = "beta";

    [JsonPropertyName("generation")]
    public long Generation { get; set; }

    [JsonPropertyName("enabled")]
    public bool Enabled { get; set; }

    [JsonPropertyName("service_url")]
    public string ServiceUrl { get; set; } = "";

    [JsonPropertyName("ingest_token")]
    public string IngestToken { get; set; } = "";

    [JsonPropertyName("tls_sha256")]
    public string TlsSha256 { get; set; } = "";

    [JsonPropertyName("revision")]
    public string Revision { get; set; } = "";
}

public sealed class BuildIdentity
{
    [JsonPropertyName("version")]
    public string Version { get; set; } = "";

    [JsonPropertyName("commit")]
    public string Commit { get; set; } = "";

    [JsonPropertyName("dirty")]
    public bool Dirty { get; set; }

    [JsonPropertyName("build_id")]
    public string BuildId { get; set; } = "";

    [JsonPropertyName("update_repository")]
    public string UpdateRepository { get; set; } = "";

    [JsonPropertyName("update_channel")]
    public string UpdateChannel { get; set; } = "";

    [JsonPropertyName("update_npm_package")]
    public string UpdateNpmPackage { get; set; } = "";
}

public sealed class SemVersion : IComparable<SemVersion>
{
    private static readonly Regex Pattern = new(
        @"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$",
        RegexOptions.Compiled);

    private readonly int[] _core;
    private readonly string[]? _prerelease;

    private SemVersion(int[] core, string[]? prerelease)
    {
        _core = core;
        _prerelease = prerelease;
    }

    public static bool TryParse(string value, out SemVersion? version)
    {
        version = null;
        var match = Pattern.Match(value?.Trim() ?? "");
        if (!match.Success
            || !int.TryParse(match.Groups[1].Value, out var major)
            || !int.TryParse(match.Groups[2].Value, out var minor)
            || !int.TryParse(match.Groups[3].Value, out var patch))
        {
            return false;
        }
        version = new SemVersion(
            [major, minor, patch],
            match.Groups[4].Success ? match.Groups[4].Value.Split('.') : null);
        return true;
    }

    public int CompareTo(SemVersion? other)
    {
        if (other is null) return 1;
        for (var index = 0; index < 3; index++)
        {
            var comparison = _core[index].CompareTo(other._core[index]);
            if (comparison != 0) return comparison;
        }
        if (_prerelease is null || other._prerelease is null)
        {
            if (_prerelease is null && other._prerelease is null) return 0;
            return _prerelease is null ? 1 : -1;
        }
        var count = Math.Min(_prerelease.Length, other._prerelease.Length);
        for (var index = 0; index < count; index++)
        {
            var left = _prerelease[index];
            var right = other._prerelease[index];
            if (left == right) continue;
            var leftNumber = int.TryParse(left, out var leftValue);
            var rightNumber = int.TryParse(right, out var rightValue);
            if (leftNumber && rightNumber) return leftValue.CompareTo(rightValue);
            if (leftNumber != rightNumber) return leftNumber ? -1 : 1;
            return string.CompareOrdinal(left, right);
        }
        return _prerelease.Length.CompareTo(other._prerelease.Length);
    }
}
