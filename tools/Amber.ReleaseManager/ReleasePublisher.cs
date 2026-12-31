using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Amber.ReleaseManager;

public sealed class ReleasePublisher
{
    public const string FeedAssetName = "amber-feed.json";
    public const string ManifestAssetName = "amber-update.json";
    public const string TelemetryAssetName = "endpoint.json";
    public const string TelemetryAppId = "amber";

    private static readonly Regex TagPattern = new(
        @"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$", RegexOptions.Compiled);
    private static readonly Regex FingerprintPattern = new(
        @"^[0-9a-f]{64}$", RegexOptions.Compiled);

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
        WriteIndented = true,
    };

    private readonly GitHubReleaseService _github;

    public ReleasePublisher(GitHubReleaseService github)
    {
        _github = github;
    }

    public static string FeedTag(string channel) => $"amber-{NormaliseChannel(channel)}-feed";

    public static string TelemetryTag(string channel) =>
        $"telemetry-config-{TelemetryAppId}-{NormaliseChannel(channel)}";

    public static TelemetryConfiguration CreateTelemetryConfiguration(
        string channel,
        bool enabled,
        string serviceUrl,
        string ingestToken,
        string tlsSha256,
        string? revision = null,
        long? generation = null)
    {
        channel = NormaliseChannel(channel);
        revision = (revision ?? DateTimeOffset.UtcNow.ToString("O")).Trim();
        if (revision.Length > 128) throw new ArgumentException("埋点配置 revision 过长");
        generation ??= DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        if (generation < 1) throw new ArgumentException("埋点配置 generation 必须是正整数");
        if (!enabled)
        {
            return new TelemetryConfiguration
            {
                AppId = TelemetryAppId,
                Channel = channel,
                Generation = generation.Value,
                Enabled = false,
                Revision = revision,
            };
        }

        serviceUrl = serviceUrl.Trim().TrimEnd('/');
        if (!Uri.TryCreate(serviceUrl, UriKind.Absolute, out var uri)
            || (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps)
            || string.IsNullOrWhiteSpace(uri.Host)
            || !string.IsNullOrEmpty(uri.UserInfo)
            || !string.IsNullOrEmpty(uri.Query)
            || !string.IsNullOrEmpty(uri.Fragment)
            || uri.AbsolutePath != "/")
            throw new ArgumentException("埋点服务器必须是 HTTP(S) origin，不能包含路径、凭据、查询或片段");

        var loopback = uri.Host.Equals("localhost", StringComparison.OrdinalIgnoreCase)
            || IPAddress.TryParse(uri.Host, out var address) && IPAddress.IsLoopback(address);
        if (uri.Scheme != Uri.UriSchemeHttps && !loopback)
            throw new ArgumentException("非本机埋点服务器必须使用 HTTPS");

        ingestToken = ingestToken.Trim();
        if (Encoding.UTF8.GetByteCount(ingestToken) > CredentialStore.MaximumCredentialBlobBytes
            || ingestToken.Any(character => character is < (char)0x21 or > (char)0x7e))
            throw new ArgumentException("埋点 ingest token 包含不支持的字符或长度异常");
        if (!loopback && string.IsNullOrEmpty(ingestToken))
            throw new ArgumentException("公网埋点服务器必须配置 ingest token");

        tlsSha256 = tlsSha256.Replace(":", "").Replace(" ", "").Trim().ToLowerInvariant();
        if (!string.IsNullOrEmpty(tlsSha256) && !FingerprintPattern.IsMatch(tlsSha256))
            throw new ArgumentException("TLS 指纹必须是 64 位 SHA-256 十六进制值");
        if (!string.IsNullOrEmpty(tlsSha256) && uri.Scheme != Uri.UriSchemeHttps)
            throw new ArgumentException("只有 HTTPS 埋点服务器可以配置 TLS 指纹");

        return new TelemetryConfiguration
        {
            AppId = TelemetryAppId,
            Channel = channel,
            Generation = generation.Value,
            Enabled = true,
            ServiceUrl = serviceUrl,
            IngestToken = ingestToken,
            TlsSha256 = tlsSha256,
            Revision = revision,
        };
    }

    public async Task<TelemetryConfiguration?> LoadTelemetryConfigurationAsync(
        string channel,
        CancellationToken cancellationToken = default)
    {
        channel = NormaliseChannel(channel);
        var release = await _github.GetReleaseByTagAsync(TelemetryTag(channel), cancellationToken);
        if (release is null) return null;
        var asset = release.Assets.FirstOrDefault(
            item => item.Name.Equals(TelemetryAssetName, StringComparison.OrdinalIgnoreCase));
        if (asset is null) return null;
        try
        {
            var content = await _github.DownloadTextAssetAsync(
                asset.BrowserDownloadUrl, cancellationToken);
            return ParseTelemetryConfiguration(content, channel);
        }
        catch (JsonException error)
        {
            throw new InvalidOperationException("远程埋点配置不是有效 JSON", error);
        }
    }

    public static TelemetryConfiguration ParseTelemetryConfiguration(
        string content,
        string expectedChannel)
    {
        expectedChannel = NormaliseChannel(expectedChannel);
        using var document = JsonDocument.Parse(content);
        if (document.RootElement.ValueKind != JsonValueKind.Object
            || HasNonEmptyProperty(document.RootElement, "admin_token")
            || HasNonEmptyProperty(document.RootElement, "management_token"))
            throw new InvalidOperationException("远程埋点配置包含禁止的管理凭据");
        var configuration = JsonSerializer.Deserialize<TelemetryConfiguration>(
            content, JsonOptions);
        if (configuration is null
            || configuration.Schema != 2
            || !string.Equals(
                configuration.AppId, TelemetryAppId, StringComparison.Ordinal)
            || !string.Equals(
                configuration.Channel, expectedChannel, StringComparison.Ordinal)
            || configuration.Generation < 1)
            throw new InvalidOperationException("远程埋点配置身份、频道或 generation 无效");
        return CreateTelemetryConfiguration(
            expectedChannel,
            configuration.Enabled,
            configuration.ServiceUrl,
            configuration.IngestToken,
            configuration.TlsSha256,
            configuration.Revision,
            configuration.Generation);
    }

    private static bool HasNonEmptyProperty(JsonElement root, string name)
    {
        return root.TryGetProperty(name, out var value)
            && value.ValueKind is not (JsonValueKind.Null or JsonValueKind.Undefined)
            && !string.IsNullOrWhiteSpace(value.ToString());
    }

    public async Task<TelemetryConfiguration> PublishTelemetryConfigurationAsync(
        string channel,
        bool enabled,
        string serviceUrl,
        string ingestToken,
        string tlsSha256,
        CancellationToken cancellationToken = default)
    {
        channel = NormaliseChannel(channel);
        var previous = await LoadTelemetryConfigurationAsync(channel, cancellationToken);
        var generation = Math.Max(
            DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
            checked((previous?.Generation ?? 0) + 1));
        var configuration = CreateTelemetryConfiguration(
            channel,
            enabled,
            serviceUrl,
            ingestToken,
            tlsSha256,
            generation: generation);
        var telemetryRelease = await EnsureTelemetryReleaseAsync(channel, cancellationToken);
        telemetryRelease = await _github.GetReleaseAsync(
            telemetryRelease.Id, cancellationToken);
        await ReplaceJsonAssetAsync(
            telemetryRelease,
            TelemetryAssetName,
            JsonBytes(configuration),
            cancellationToken);
        return configuration;
    }

    private async Task ReplaceJsonAssetAsync(
        GitHubRelease release,
        string canonicalName,
        byte[] content,
        CancellationToken cancellationToken)
    {
        await ReleaseAssetReplacement.ReplaceAsync(
            release.Assets,
            canonicalName,
            (temporaryName, token) => _github.UploadBytesAsync(
                release.Id,
                temporaryName,
                content,
                "application/json",
                token),
            _github.RenameAssetAsync,
            _github.DeleteAssetAsync,
            cancellationToken);
    }

    public async Task<GitHubRelease> PublishVersionAsync(
        string version,
        string tag,
        string title,
        string notes,
        string installerPath,
        string channel,
        NpmDistribution npmDistribution,
        CancellationToken cancellationToken = default)
    {
        channel = NormaliseChannel(channel);
        if (!SemVersion.TryParse(version, out _))
            throw new ArgumentException("版本必须符合 SemVer，例如 0.2.0-beta.1");
        if (!TagPattern.IsMatch(tag)) throw new ArgumentException("Release tag 格式无效");
        if (!File.Exists(installerPath)) throw new FileNotFoundException("安装包不存在", installerPath);
        if (!installerPath.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("安装包必须是 .exe 文件");

        var installer = new FileInfo(installerPath);
        var expectedInstallerName = $"Amber-Setup-{version}.exe";
        if (!installer.Name.Equals(expectedInstallerName, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException($"安装包文件名必须是 {expectedInstallerName}");
        if (installer.Length <= 0 || installer.Length > 250L * 1024 * 1024)
            throw new ArgumentException("安装包大小必须在 0 到 250 MB 之间");

        var existing = await _github.GetReleaseByTagAsync(tag, cancellationToken);
        if (existing is not null) throw new InvalidOperationException($"Release tag 已存在: {tag}");

        var prerelease = channel != "stable";
        var draft = await _github.CreateReleaseAsync(
            tag, title, notes, draft: true, prerelease, cancellationToken);
        try
        {
            await _github.UploadFileAsync(
                draft.Id,
                installer.FullName,
                installer.Name,
                "application/vnd.microsoft.portable-executable",
                cancellationToken);
            var digest = await ComputeSha256Async(installer.FullName, cancellationToken);
            var updateRelease = new UpdateRelease
            {
                Version = version,
                Tag = tag,
                Name = title,
                Notes = notes,
                PublishedAt = DateTimeOffset.UtcNow.ToString("O"),
                Installer = new UpdateInstaller
                {
                    Name = installer.Name,
                    Url = TaggedAssetUrl(_github.Repository, tag, installer.Name),
                    Sha256 = digest,
                    Size = installer.Length,
                    Npm = npmDistribution,
                },
            };
            var manifest = new VersionManifest
            {
                Repository = _github.Repository,
                Channel = channel,
                Release = updateRelease,
            };
            var published = await ReleasePublicationTransaction.CompleteAsync(
                async token =>
                {
                    await _github.UploadBytesAsync(
                        draft.Id,
                        ManifestAssetName,
                        JsonBytes(manifest),
                        "application/json",
                        token);
                },
                token => _github.UpdateReleaseAsync(
                    draft.Id, title, notes, draft: false, prerelease, token),
                async (_, token) =>
                {
                    var verified = await _github.GetReleaseAsync(draft.Id, token);
                    var installerAsset = verified.Assets.FirstOrDefault(
                        asset => asset.Name.Equals(
                            installer.Name,
                            StringComparison.OrdinalIgnoreCase))
                        ?? throw new InvalidOperationException("正式 Release 中未找到安装包资产");
                    if (!IsTaggedAssetUrl(
                            installerAsset.BrowserDownloadUrl,
                            _github.Repository,
                            tag,
                            installer.Name))
                        throw new InvalidOperationException("GitHub 未返回基于正式 tag 的安装包 URL");
                    await UpdateFeedAsync(
                        channel,
                        feed => feed.Latest = updateRelease,
                        token);
                    return verified;
                },
                async token =>
                {
                    await _github.UpdateReleaseAsync(
                        draft.Id, title, notes, draft: true, prerelease, token);
                },
                cancellationToken);
            return published;
        }
        catch (Exception error)
        {
            var state = error is AggregateException
                ? "Release 草稿回滚失败，请立即检查远程状态"
                : "GitHub 上保留了安全草稿供检查";
            throw new InvalidOperationException(
                $"发布未完成；{state} ({tag}): {error.Message}",
                error);
        }
    }

    public static bool IsTaggedAssetUrl(
        string url,
        string repository,
        string tag,
        string assetName)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri)
            || uri.Scheme != Uri.UriSchemeHttps
            || !uri.Host.Equals("github.com", StringComparison.OrdinalIgnoreCase)
            || !string.IsNullOrEmpty(uri.Query)
            || !string.IsNullOrEmpty(uri.Fragment))
            return false;
        var expected = $"/{repository}/releases/download/{tag}/{assetName}";
        return Uri.UnescapeDataString(uri.AbsolutePath).Equals(
            expected, StringComparison.OrdinalIgnoreCase);
    }

    public static string TaggedAssetUrl(
        string repository,
        string tag,
        string assetName)
    {
        return $"https://github.com/{repository}/releases/download/" +
            $"{Uri.EscapeDataString(tag)}/{Uri.EscapeDataString(assetName)}";
    }

    public async Task DeleteVersionAsync(
        GitHubRelease release,
        string channel,
        CancellationToken cancellationToken = default)
    {
        if (release.TagName.StartsWith("amber-", StringComparison.OrdinalIgnoreCase)
            && release.TagName.EndsWith("-feed", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("频道 feed 不能作为普通版本删除");
        var releaseChannel = await ReadReleaseChannelAsync(release, cancellationToken)
            ?? NormaliseChannel(channel);
        await _github.DeleteReleaseAndTagAsync(release, cancellationToken);
        await RebuildLatestFeedAsync(releaseChannel, cancellationToken);
    }

    public async Task PushMessageAsync(
        string channel,
        string title,
        string body,
        string level,
        int expiresHours,
        CancellationToken cancellationToken = default)
    {
        title = title.Trim();
        body = body.Trim();
        level = level.Trim().ToLowerInvariant();
        if (title.Length is < 1 or > 120) throw new ArgumentException("消息标题长度必须为 1 到 120");
        if (body.Length is < 1 or > 5000) throw new ArgumentException("消息正文长度必须为 1 到 5000");
        if (level is not ("info" or "warning" or "error")) throw new ArgumentException("消息级别无效");
        if (expiresHours is < 1 or > 24 * 30) throw new ArgumentException("有效期必须为 1 小时到 30 天");

        var now = DateTimeOffset.UtcNow;
        await UpdateFeedAsync(
            channel,
            feed => feed.Message = new ReleaseMessage
            {
                Id = Guid.NewGuid().ToString("N"),
                Title = title,
                Body = body,
                Level = level,
                PublishedAt = now.ToString("O"),
                ExpiresAt = now.AddHours(expiresHours).ToString("O"),
            },
            cancellationToken);
    }

    public Task SetMessageAsync(
        string channel,
        ReleaseMessage? message,
        CancellationToken cancellationToken = default)
    {
        var snapshot = CopyReleaseMessage(message);
        return UpdateFeedAsync(channel, feed => feed.Message = snapshot, cancellationToken);
    }

    public static ReleaseMessage? CopyReleaseMessage(ReleaseMessage? message) =>
        message is null
            ? null
            : new ReleaseMessage
            {
                Id = message.Id,
                Title = message.Title,
                Body = message.Body,
                Level = message.Level,
                PublishedAt = message.PublishedAt,
                ExpiresAt = message.ExpiresAt,
            };

    public static bool ReleaseMessagesEqual(ReleaseMessage? first, ReleaseMessage? second)
    {
        if (first is null || second is null) return first is null && second is null;
        return first.Id == second.Id
            && first.Title == second.Title
            && first.Body == second.Body
            && first.Level == second.Level
            && first.PublishedAt == second.PublishedAt
            && first.ExpiresAt == second.ExpiresAt;
    }

    public async Task ClearMessageAsync(
        string channel,
        CancellationToken cancellationToken = default)
    {
        await UpdateFeedAsync(channel, feed => feed.Message = null, cancellationToken);
    }

    public async Task RebuildLatestFeedAsync(
        string channel,
        CancellationToken cancellationToken = default)
    {
        channel = NormaliseChannel(channel);
        var releases = await _github.GetReleasesAsync(cancellationToken);
        UpdateRelease? newest = null;
        SemVersion? newestVersion = null;

        foreach (var release in releases.Where(item => !item.Draft && item.TagName != FeedTag(channel)))
        {
            var manifestAsset = release.Assets.FirstOrDefault(
                asset => asset.Name.Equals(ManifestAssetName, StringComparison.OrdinalIgnoreCase));
            if (manifestAsset is null) continue;
            try
            {
                var manifest = JsonSerializer.Deserialize<VersionManifest>(
                    await _github.DownloadTextAssetAsync(manifestAsset.BrowserDownloadUrl, cancellationToken),
                    JsonOptions);
                if (manifest is null
                    || !manifest.Repository.Equals(_github.Repository, StringComparison.OrdinalIgnoreCase)
                    || !manifest.Channel.Equals(channel, StringComparison.OrdinalIgnoreCase)
                    || !SemVersion.TryParse(manifest.Release.Version, out var version))
                    continue;
                if (newestVersion is null || version!.CompareTo(newestVersion) > 0)
                {
                    newestVersion = version;
                    newest = manifest.Release;
                }
            }
            catch (Exception)
            {
                // A malformed third-party or partial release is ignored when rebuilding the feed.
            }
        }
        await UpdateFeedAsync(channel, feed => feed.Latest = newest, cancellationToken);
    }

    public async Task<UpdateFeed> LoadFeedAsync(
        string channel,
        CancellationToken cancellationToken = default)
    {
        channel = NormaliseChannel(channel);
        var release = await _github.GetReleaseByTagAsync(FeedTag(channel), cancellationToken);
        if (release is null) return NewFeed(channel);
        var asset = release.Assets.FirstOrDefault(
            item => item.Name.Equals(FeedAssetName, StringComparison.OrdinalIgnoreCase));
        if (asset is null) return NewFeed(channel);
        try
        {
            var feed = JsonSerializer.Deserialize<UpdateFeed>(
                await _github.DownloadTextAssetAsync(asset.BrowserDownloadUrl, cancellationToken),
                JsonOptions);
            if (feed is null
                || feed.Schema != 1
                || !feed.Repository.Equals(_github.Repository, StringComparison.OrdinalIgnoreCase)
                || !feed.Channel.Equals(channel, StringComparison.OrdinalIgnoreCase))
                return NewFeed(channel);
            return feed;
        }
        catch (JsonException)
        {
            return NewFeed(channel);
        }
    }

    private async Task UpdateFeedAsync(
        string channel,
        Action<UpdateFeed> update,
        CancellationToken cancellationToken)
    {
        channel = NormaliseChannel(channel);
        var feed = await LoadFeedAsync(channel, cancellationToken);
        update(feed);
        feed.GeneratedAt = DateTimeOffset.UtcNow.ToString("O");

        var feedRelease = await EnsureFeedReleaseAsync(channel, cancellationToken);
        feedRelease = await _github.GetReleaseAsync(feedRelease.Id, cancellationToken);
        await ReplaceJsonAssetAsync(
            feedRelease,
            FeedAssetName,
            JsonBytes(feed),
            cancellationToken);
    }

    private async Task<GitHubRelease> EnsureFeedReleaseAsync(
        string channel,
        CancellationToken cancellationToken)
    {
        var tag = FeedTag(channel);
        var release = await _github.GetReleaseByTagAsync(tag, cancellationToken);
        if (release is not null) return release;
        return await _github.CreateReleaseAsync(
            tag,
            $"Amber {channel} feed",
            "Amber release manager controlled feed. Do not edit assets manually.",
            draft: false,
            prerelease: true,
            cancellationToken);
    }

    private async Task<GitHubRelease> EnsureTelemetryReleaseAsync(
        string channel,
        CancellationToken cancellationToken)
    {
        var tag = TelemetryTag(channel);
        var release = await _github.GetReleaseByTagAsync(tag, cancellationToken);
        if (release is not null) return release;
        return await _github.CreateReleaseAsync(
            tag,
            $"Amber {channel} telemetry config",
            "Amber release manager controlled telemetry endpoint. Do not edit assets manually.",
            draft: false,
            prerelease: true,
            cancellationToken);
    }

    private async Task<string?> ReadReleaseChannelAsync(
        GitHubRelease release,
        CancellationToken cancellationToken)
    {
        var asset = release.Assets.FirstOrDefault(
            item => item.Name.Equals(ManifestAssetName, StringComparison.OrdinalIgnoreCase));
        if (asset is null) return null;
        var content = await _github.DownloadTextAssetAsync(
            asset.BrowserDownloadUrl,
            cancellationToken);
        return ParseReleaseChannel(content);
    }

    public static string ParseReleaseChannel(string content)
    {
        VersionManifest? manifest;
        try
        {
            manifest = JsonSerializer.Deserialize<VersionManifest>(content, JsonOptions);
        }
        catch (JsonException error)
        {
            throw new InvalidOperationException("版本 manifest JSON 无效", error);
        }
        if (manifest is null)
            throw new InvalidOperationException("版本 manifest 缺少有效频道");
        try
        {
            return NormaliseChannel(manifest.Channel);
        }
        catch (ArgumentException error)
        {
            throw new InvalidOperationException("版本 manifest 缺少有效频道", error);
        }
    }

    private UpdateFeed NewFeed(string channel) => new()
    {
        Repository = _github.Repository,
        Channel = NormaliseChannel(channel),
        GeneratedAt = DateTimeOffset.UtcNow.ToString("O"),
    };

    private static string NormaliseChannel(string channel)
    {
        channel = channel.Trim().ToLowerInvariant();
        return channel is "beta" or "stable"
            ? channel
            : throw new ArgumentException("频道只能是 beta 或 stable");
    }

    private static byte[] JsonBytes<T>(T value)
    {
        return Encoding.UTF8.GetBytes(
            JsonSerializer.Serialize(value, JsonOptions) + Environment.NewLine);
    }

    private static async Task<string> ComputeSha256Async(
        string path,
        CancellationToken cancellationToken)
    {
        await using var stream = new FileStream(
            path, FileMode.Open, FileAccess.Read, FileShare.Read, 1024 * 1024, true);
        var digest = await SHA256.HashDataAsync(stream, cancellationToken);
        return Convert.ToHexString(digest).ToLowerInvariant();
    }
}
