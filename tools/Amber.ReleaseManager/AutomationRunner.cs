using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;

namespace Amber.ReleaseManager;

public sealed class AutomationResult
{
    public bool Success { get; set; }
    public string Mode { get; set; } = "";
    public string Repository { get; set; } = "";
    public Dictionary<string, object?> Details { get; set; } = [];
    public string Error { get; set; } = "";
}

public static class AutomationRunner
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        WriteIndented = true,
    };

    private static async Task<(ReleaseManagerSettings Settings, string Token)> LoadRemoteConfigurationAsync()
    {
        var settings = SettingsStore.Load();
        var token = CredentialStore.Load();
        if (string.IsNullOrWhiteSpace(settings.Repository))
            throw new InvalidOperationException("发布管理器尚未保存 GitHub 仓库配置");
        if (string.IsNullOrWhiteSpace(token))
            throw new InvalidOperationException("Windows Credential Manager 中没有 GitHub PAT");
        await Task.CompletedTask;
        return (settings, token);
    }

    public static async Task<AutomationResult> RunLocalSelfTestAsync()
    {
        var result = new AutomationResult { Mode = "local-self-test" };
        var temporaryDirectory = Path.Combine(
            Path.GetTempPath(), $"amber-release-manager-{Guid.NewGuid():N}");
        var credentialTarget = $"Amber.ReleaseManager.SelfTest.{Guid.NewGuid():N}";
        var telemetryCredentialTarget = $"Amber.ReleaseManager.TelemetrySelfTest.{Guid.NewGuid():N}";
        try
        {
            Directory.CreateDirectory(temporaryDirectory);
            var settingsPath = Path.Combine(temporaryDirectory, "settings.json");
            var expected = new ReleaseManagerSettings
            {
                Repository = "example/amber",
                ProjectDirectory = @"C:\project",
                InstallerPath = @"C:\project\release\Amber-Setup-0.2.0.exe",
                Channel = "beta",
                NpmPackage = "example-amber-updates",
                PollSeconds = ReleaseManagerSettings.DefaultPollSeconds,
                Mirrors = ReleaseManagerSettings.DefaultMirrors,
                SignerThumbprint = "ABCDEF",
                TelemetryEnabled = true,
                TelemetryServerUrl = "https://telemetry.example.com:8787",
                TelemetryTlsSha256 = new string('a', 64),
                SaveToken = true,
            };
            SettingsStore.SaveTo(settingsPath, expected);
            var loaded = SettingsStore.LoadFrom(settingsPath);
            if (loaded.Repository != expected.Repository
                || loaded.PollSeconds != ReleaseManagerSettings.DefaultPollSeconds
                || loaded.NpmPackage != expected.NpmPackage
                || loaded.Mirrors != expected.Mirrors
                || !loaded.TelemetryEnabled
                || loaded.TelemetryServerUrl != expected.TelemetryServerUrl
                || loaded.TelemetryTlsSha256 != expected.TelemetryTlsSha256)
                throw new InvalidOperationException("本地配置 round-trip 失败");

            var projectRoot = Path.Combine(temporaryDirectory, "project");
            var nestedDirectory = Path.Combine(
                projectRoot, "tools", "Amber.ReleaseManager", "publish");
            Directory.CreateDirectory(nestedDirectory);
            File.WriteAllText(Path.Combine(projectRoot, "release-manager.bat"), "", Encoding.UTF8);
            File.WriteAllText(
                Path.Combine(projectRoot, "tools", "Amber.ReleaseManager", "Amber.ReleaseManager.csproj"),
                "",
                Encoding.UTF8);
            if (SettingsStore.FindProjectRoot(nestedDirectory) != projectRoot)
                throw new InvalidOperationException("无法从发布目录定位项目根目录");

            var legacySettingsPath = Path.Combine(temporaryDirectory, "legacy", "settings.json");
            var migratedSettingsPath = Path.Combine(projectRoot, SettingsStore.SettingsFileName);
            SettingsStore.SaveTo(legacySettingsPath, expected);
            var migrated = SettingsStore.LoadWithMigration(
                migratedSettingsPath,
                legacySettingsPath);
            if (migrated.Repository != expected.Repository
                || !File.Exists(migratedSettingsPath)
                || File.Exists(legacySettingsPath))
                throw new InvalidOperationException("旧配置未迁移到项目根目录");

            const string testToken = "github_pat_amber_release_manager_self_test";
            CredentialStore.SaveForTarget(credentialTarget, testToken);
            if (CredentialStore.LoadForTarget(credentialTarget) != testToken)
                throw new InvalidOperationException("Windows Credential Manager round-trip 失败");
            CredentialStore.DeleteForTarget(credentialTarget);
            if (CredentialStore.LoadForTarget(credentialTarget) != "")
                throw new InvalidOperationException("Windows Credential Manager 删除失败");

            const string telemetryToken = "amber_ingest_self_test";
            CredentialStore.SaveForTarget(telemetryCredentialTarget, telemetryToken);
            if (CredentialStore.LoadForTarget(telemetryCredentialTarget) != telemetryToken)
                throw new InvalidOperationException("埋点 token 凭据 round-trip 失败");
            CredentialStore.DeleteForTarget(telemetryCredentialTarget);

            var telemetry = ReleasePublisher.CreateTelemetryConfiguration(
                expected.Channel,
                enabled: true,
                expected.TelemetryServerUrl,
                telemetryToken,
                expected.TelemetryTlsSha256,
                revision: "self-test",
                generation: 10);
            var telemetryJson = JsonSerializer.Serialize(telemetry, JsonOptions);
            var telemetryCopy = JsonSerializer.Deserialize<TelemetryConfiguration>(
                telemetryJson, JsonOptions);
            if (telemetryCopy?.Schema != 2
                || telemetryCopy.AppId != ReleasePublisher.TelemetryAppId
                || telemetryCopy.Channel != expected.Channel
                || telemetryCopy.Generation != 10
                || telemetryCopy.ServiceUrl != expected.TelemetryServerUrl
                || telemetryCopy.IngestToken != telemetryToken
                || telemetryCopy.TlsSha256 != expected.TelemetryTlsSha256
                || telemetryJson.Contains("admin", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("埋点配置 JSON round-trip 失败");
            RequireArgumentError(
                () => ReleasePublisher.CreateTelemetryConfiguration(
                    "beta", true, "http://telemetry.example.com:8787", telemetryToken, ""),
                "公网 HTTP");
            RequireArgumentError(
                () => ReleasePublisher.CreateTelemetryConfiguration(
                    "beta", true, "https://telemetry.example.com:8787", "", ""),
                "缺失 ingest token");
            RequireArgumentError(
                () => ReleasePublisher.CreateTelemetryConfiguration(
                    "beta", true, "https://user:secret@telemetry.example.com/path", telemetryToken, ""),
                "带凭据和路径的 URL");
            RequireArgumentError(
                () => ReleasePublisher.CreateTelemetryConfiguration(
                    "beta", true, "https://telemetry.example.com:8787", telemetryToken, "bad"),
                "无效 TLS 指纹");
            var disabledTelemetry = ReleasePublisher.CreateTelemetryConfiguration(
                expected.Channel, false, expected.TelemetryServerUrl, telemetryToken,
                expected.TelemetryTlsSha256, revision: "disabled-self-test", generation: 11);
            if (disabledTelemetry.Enabled
                || disabledTelemetry.ServiceUrl != ""
                || disabledTelemetry.IngestToken != ""
                || disabledTelemetry.TlsSha256 != "")
                throw new InvalidOperationException("停用埋点配置仍包含远程字段");
            RequireInvalidOperation(
                () => ReleasePublisher.ParseTelemetryConfiguration(
                    "{\"schema\":2,\"app_id\":\"amber\",\"channel\":\"beta\","
                    + "\"generation\":1,\"enabled\":false,\"admin_token\":\"forbidden\"}",
                    "beta"),
                "包含后台管理 token 的远程 JSON");

            if (!SemVersion.TryParse("1.0.0-beta.10", out var beta)
                || !SemVersion.TryParse("1.0.0", out var stable)
                || beta!.CompareTo(stable) >= 0)
                throw new InvalidOperationException("SemVer 比较失败");

            if (!GitHubReleaseService.IsIgnorableTagDeleteStatus(HttpStatusCode.NotFound)
                || !GitHubReleaseService.IsIgnorableTagDeleteStatus(HttpStatusCode.Conflict)
                || !GitHubReleaseService.IsIgnorableTagDeleteStatus(HttpStatusCode.UnprocessableEntity)
                || GitHubReleaseService.IsIgnorableTagDeleteStatus(HttpStatusCode.InternalServerError))
                throw new InvalidOperationException("tag 删除幂等状态判断失败");

            if (!ReleasePublisher.IsTaggedAssetUrl(
                    "https://github.com/example/amber/releases/download/v1.0.0/Amber-Setup-1.0.0.exe",
                    "example/amber", "v1.0.0", "Amber-Setup-1.0.0.exe")
                || ReleasePublisher.IsTaggedAssetUrl(
                    "https://github.com/example/amber/releases/download/untagged-123/Amber-Setup-1.0.0.exe",
                    "example/amber", "v1.0.0", "Amber-Setup-1.0.0.exe"))
                throw new InvalidOperationException("正式 Release 资产 URL 判断失败");

            var feed = new UpdateFeed
            {
                Repository = expected.Repository,
                Channel = expected.Channel,
                GeneratedAt = DateTimeOffset.UtcNow.ToString("O"),
                Message = new ReleaseMessage
                {
                    Id = Guid.NewGuid().ToString("N"),
                    Title = "Self test",
                    Body = "Feed serialization",
                    Level = "info",
                },
            };
            var feedJson = JsonSerializer.Serialize(feed, JsonOptions);
            var feedCopy = JsonSerializer.Deserialize<UpdateFeed>(feedJson, JsonOptions);
            if (feedCopy?.Message?.Title != "Self test")
                throw new InvalidOperationException("feed JSON round-trip 失败");

            result.Success = true;
            result.Repository = expected.Repository;
            result.Details["settingsPath"] = settingsPath;
            result.Details["credentialRoundTrip"] = true;
            result.Details["telemetryCredentialRoundTrip"] = true;
            result.Details["telemetryJson"] = true;
            result.Details["telemetryValidation"] = true;
            result.Details["semver"] = true;
            result.Details["tagDeleteIdempotency"] = true;
            result.Details["taggedAssetUrl"] = true;
            result.Details["feedJson"] = true;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        finally
        {
            try { CredentialStore.DeleteForTarget(credentialTarget); } catch { }
            try { CredentialStore.DeleteForTarget(telemetryCredentialTarget); } catch { }
            try { Directory.Delete(temporaryDirectory, true); } catch { }
        }
        await Task.CompletedTask;
        return result;
    }

    public static async Task<AutomationResult> RunRemoteSmokeTestAsync()
    {
        var result = new AutomationResult { Mode = "remote-smoke-test" };
        GitHubRelease? smokeRelease = null;
        GitHubReleaseService? github = null;
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();

            github = new GitHubReleaseService(settings.Repository, token);
            var repository = await github.GetRepositoryAsync();
            if (repository.IsPrivate)
                throw new InvalidOperationException("自动更新远程冒烟要求公开 GitHub 仓库");
            if (repository.Permissions is { Push: false })
                throw new InvalidOperationException("PAT 没有仓库写权限");
            var releases = await github.GetReleasesAsync();
            var branchReady = !string.IsNullOrWhiteSpace(repository.DefaultBranch)
                && await github.HasBranchCommitAsync(repository.DefaultBranch);

            var tag = $"amber-manager-smoke-{DateTimeOffset.UtcNow:yyyyMMddHHmmss}";
            smokeRelease = await github.CreateReleaseAsync(
                tag,
                "Amber release manager smoke test",
                "Temporary draft created by automated smoke testing.",
                draft: true,
                prerelease: true);
            var content = Encoding.UTF8.GetBytes(
                JsonSerializer.Serialize(new { schema = 1, generated_at = DateTimeOffset.UtcNow }));
            await github.UploadBytesAsync(
                smokeRelease.Id, "smoke.json", content, "application/json");
            var verified = await github.GetReleaseAsync(smokeRelease.Id);
            if (verified.Assets.All(asset => asset.Name != "smoke.json"))
                throw new InvalidOperationException("测试资产上传后未出现在草稿 Release 中");
            await github.DeleteReleaseAndTagAsync(smokeRelease);
            smokeRelease = null;

            result.Success = true;
            result.Repository = repository.FullName;
            result.Details["existingReleaseCount"] = releases.Count;
            result.Details["repositorySize"] = repository.Size;
            result.Details["defaultBranch"] = repository.DefaultBranch;
            result.Details["defaultBranchReady"] = branchReady;
            result.Details["draftCreated"] = true;
            result.Details["assetUploaded"] = true;
            result.Details["draftDeleted"] = true;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        finally
        {
            if (github is not null && smokeRelease is not null)
            {
                try { await github.DeleteReleaseAndTagAsync(smokeRelease); } catch { }
            }
            github?.Dispose();
        }
        return result;
    }

    public static async Task<AutomationResult> RunFeedSmokeTestAsync()
    {
        var result = new AutomationResult { Mode = "feed-smoke-test" };
        GitHubReleaseService? github = null;
        ReleasePublisher? publisher = null;
        var messagePublished = false;
        string? feedChannel = null;
        ReleaseMessage? originalMessage = null;
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            github = new GitHubReleaseService(settings.Repository, token);
            var repository = await github.GetRepositoryAsync();
            if (repository.IsPrivate)
                throw new InvalidOperationException("feed 冒烟要求公开 GitHub 仓库");
            if (string.IsNullOrWhiteSpace(repository.DefaultBranch)
                || !await github.HasBranchCommitAsync(repository.DefaultBranch))
                throw new InvalidOperationException("GitHub 仓库没有 commit/default branch，无法发布 feed Release");
            publisher = new ReleasePublisher(github);
            feedChannel = settings.Channel;
            originalMessage = (await publisher.LoadFeedAsync(feedChannel)).Message;

            var title = $"Amber feed smoke {DateTimeOffset.UtcNow:yyyyMMddHHmmss}";
            var body = $"Automated feed verification {Guid.NewGuid():N}";
            var started = DateTimeOffset.UtcNow;
            await publisher.PushMessageAsync(
                settings.Channel, title, body, "info", expiresHours: 1);
            messagePublished = true;

            var authenticatedFeed = await publisher.LoadFeedAsync(settings.Channel);
            var messageId = authenticatedFeed.Message?.Id
                ?? throw new InvalidOperationException("写入后 feed 中没有测试消息");
            if (authenticatedFeed.Message.Title != title || authenticatedFeed.Message.Body != body)
                throw new InvalidOperationException("写入后的测试消息内容不一致");

            var publicFeed = await ReadPublicFeedAsync(
                settings.Repository, settings.Channel, messageId, TimeSpan.FromSeconds(45));
            if (publicFeed.Message?.Title != title || publicFeed.Message.Body != body)
                throw new InvalidOperationException("公开 feed 返回的测试消息内容不一致");

            await publisher.SetMessageAsync(feedChannel, originalMessage);
            var restored = await publisher.LoadFeedAsync(feedChannel);
            if (!ReleasePublisher.ReleaseMessagesEqual(restored.Message, originalMessage))
                throw new InvalidOperationException("测试完成后未恢复原 feed 消息");
            messagePublished = false;

            result.Success = true;
            result.Repository = repository.FullName;
            result.Details["channel"] = settings.Channel;
            result.Details["feedTag"] = ReleasePublisher.FeedTag(settings.Channel);
            result.Details["messagePublished"] = true;
            result.Details["publicAssetRead"] = true;
            result.Details["messageRestored"] = true;
            result.Details["propagationSeconds"] = Math.Round(
                (DateTimeOffset.UtcNow - started).TotalSeconds, 1);
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        finally
        {
            if (messagePublished && publisher is not null && feedChannel is not null)
            {
                try
                {
                    await publisher.SetMessageAsync(feedChannel, originalMessage);
                }
                catch { }
            }
            github?.Dispose();
        }
        return result;
    }

    public static async Task<AutomationResult> RunPushTestMessageAsync()
    {
        var result = new AutomationResult { Mode = "push-test-message" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            using var github = new GitHubReleaseService(settings.Repository, token);
            var publisher = new ReleasePublisher(github);
            var nonce = Guid.NewGuid().ToString("N");
            var title = "Amber 客户端弹窗端到端测试";
            var body = $"这是一条自动化测试消息。ID: {nonce}";
            await publisher.PushMessageAsync(
                settings.Channel, title, body, "info", expiresHours: 1);
            var feed = await publisher.LoadFeedAsync(settings.Channel);
            if (feed.Message?.Body != body)
                throw new InvalidOperationException("测试消息写入后复查失败");
            result.Success = true;
            result.Repository = settings.Repository;
            result.Details["channel"] = settings.Channel;
            result.Details["messageId"] = feed.Message.Id;
            result.Details["title"] = title;
            result.Details["body"] = body;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    public static async Task<AutomationResult> RunClearMessageAsync()
    {
        var result = new AutomationResult { Mode = "clear-message" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            using var github = new GitHubReleaseService(settings.Repository, token);
            var publisher = new ReleasePublisher(github);
            await publisher.ClearMessageAsync(settings.Channel);
            var feed = await publisher.LoadFeedAsync(settings.Channel);
            if (feed.Message is not null)
                throw new InvalidOperationException("消息清除后复查仍存在");
            result.Success = true;
            result.Repository = settings.Repository;
            result.Details["channel"] = settings.Channel;
            result.Details["messageCleared"] = true;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    public static async Task<AutomationResult> RunPublishTelemetryConfigurationAsync()
    {
        var result = new AutomationResult { Mode = "publish-telemetry-config" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            var ingestToken = CredentialStore.LoadTelemetryIngestToken();
            using var github = new GitHubReleaseService(settings.Repository, token);
            var repository = await github.GetRepositoryAsync();
            RequirePublicWritableRepository(repository, "埋点配置发布");

            var publisher = new ReleasePublisher(github);
            var published = await publisher.PublishTelemetryConfigurationAsync(
                settings.Channel,
                settings.TelemetryEnabled,
                settings.TelemetryServerUrl,
                ingestToken,
                settings.TelemetryTlsSha256);
            var verified = await publisher.LoadTelemetryConfigurationAsync(settings.Channel)
                ?? throw new InvalidOperationException("埋点配置发布后无法回读");
            if (verified.Enabled != published.Enabled
                || verified.AppId != published.AppId
                || verified.Channel != published.Channel
                || verified.Generation != published.Generation
                || verified.ServiceUrl != published.ServiceUrl
                || verified.IngestToken != published.IngestToken
                || verified.TlsSha256 != published.TlsSha256
                || verified.Revision != published.Revision)
                throw new InvalidOperationException("埋点配置发布后内容不一致");

            result.Success = true;
            result.Repository = repository.FullName;
            result.Details["channel"] = settings.Channel;
            result.Details["tag"] = ReleasePublisher.TelemetryTag(settings.Channel);
            result.Details["asset"] = ReleasePublisher.TelemetryAssetName;
            result.Details["generation"] = published.Generation;
            result.Details["enabled"] = published.Enabled;
            result.Details["serviceUrl"] = published.ServiceUrl;
            result.Details["tlsPinned"] = !string.IsNullOrEmpty(published.TlsSha256);
            result.Details["revision"] = published.Revision;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    public static async Task<AutomationResult> RunPublishCurrentAsync()
    {
        var result = new AutomationResult { Mode = "publish-current" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            if (string.IsNullOrWhiteSpace(settings.ProjectDirectory))
                throw new InvalidOperationException("发布管理器尚未保存项目目录");
            var buildInfoPath = Path.Combine(
                settings.ProjectDirectory, "dist", "_internal", "build-info.json");
            if (!File.Exists(buildInfoPath))
                throw new FileNotFoundException("未找到 dist 构建身份", buildInfoPath);
            var identity = JsonSerializer.Deserialize<BuildIdentity>(
                await File.ReadAllTextAsync(buildInfoPath), JsonOptions)
                ?? throw new InvalidOperationException("构建身份 JSON 无效");
            RequireMatchingBuildTarget(identity, settings, requireNpmPackage: true);
            if (identity.Dirty) throw new InvalidOperationException("dirty 构建禁止发布");

            var installerPath = Path.Combine(
                settings.ProjectDirectory,
                "release",
                $"Amber-Setup-{identity.Version}.exe");
            if (!File.Exists(installerPath))
                throw new FileNotFoundException("未找到当前版本安装包", installerPath);
            var notesPath = Path.Combine(
                settings.ProjectDirectory,
                "release",
                $"notes-{identity.Version}.md");
            var notes = File.Exists(notesPath)
                ? await File.ReadAllTextAsync(notesPath)
                : DefaultBetaNotes(identity.Version);

            using var github = new GitHubReleaseService(settings.Repository, token);
            var repository = await github.GetRepositoryAsync();
            RequirePublicWritableRepository(repository, "版本发布");
            using var npmPublisher = new NpmPackagePublisher();
            var npmDistribution = await npmPublisher.PublishAndVerifyAsync(
                settings.ProjectDirectory,
                settings.Repository,
                settings.Channel,
                settings.NpmPackage,
                identity.Version,
                identity.BuildId,
                installerPath);
            var publisher = new ReleasePublisher(github);
            var tag = $"v{identity.Version}";
            var published = await publisher.PublishVersionAsync(
                identity.Version,
                tag,
                $"Amber {identity.Version}",
                notes,
                installerPath,
                settings.Channel,
                npmDistribution);
            var feed = await publisher.LoadFeedAsync(settings.Channel);
            if (feed.Latest?.Version != identity.Version || feed.Latest.Tag != tag)
                throw new InvalidOperationException("发布完成后 feed 未指向当前版本");

            result.Success = true;
            result.Repository = repository.FullName;
            result.Details["releaseId"] = published.Id;
            result.Details["tag"] = published.TagName;
            result.Details["version"] = identity.Version;
            result.Details["channel"] = settings.Channel;
            result.Details["installer"] = feed.Latest.Installer.Name;
            result.Details["sha256"] = feed.Latest.Installer.Sha256;
            result.Details["size"] = feed.Latest.Installer.Size;
            result.Details["npmPackage"] = npmDistribution.Package;
            result.Details["npmVersion"] = npmDistribution.Version;
            result.Details["npmUrl"] = npmDistribution.Url;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    public static async Task<AutomationResult> RunReleasePreflightAsync()
    {
        var result = new AutomationResult { Mode = "release-preflight" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            if (string.IsNullOrWhiteSpace(settings.ProjectDirectory))
                throw new InvalidOperationException("发布管理器尚未保存项目目录");
            var projectDirectory = Path.GetFullPath(settings.ProjectDirectory);
            if (!Directory.Exists(projectDirectory)
                || !File.Exists(Path.Combine(projectDirectory, "build.ps1")))
                throw new InvalidOperationException("发布管理器项目目录无效");

            var channel = ReleasePublisher.FeedTag(settings.Channel);
            var npmPackage = NpmPackagePublisher.NormalisePackageName(settings.NpmPackage);
            using var github = new GitHubReleaseService(settings.Repository, token);
            var repository = await github.GetRepositoryAsync();
            RequirePublicWritableRepository(repository, "版本发布预检");
            if (string.IsNullOrWhiteSpace(repository.DefaultBranch)
                || !await github.HasBranchCommitAsync(repository.DefaultBranch))
                throw new InvalidOperationException("GitHub 仓库没有可用于创建 Release tag 的默认分支");

            result.Success = true;
            result.Repository = repository.FullName;
            result.Details["projectDirectory"] = projectDirectory;
            result.Details["channel"] = settings.Channel;
            result.Details["feedTag"] = channel;
            result.Details["npmPackage"] = npmPackage;
            result.Details["defaultBranch"] = repository.DefaultBranch;
            result.Details["credentialPresent"] = true;
            result.Details["signingConfigured"] = !string.IsNullOrWhiteSpace(
                settings.SignerThumbprint);
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    internal static void RequirePublicWritableRepository(
        GitHubRepository repository,
        string operation)
    {
        if (repository.IsPrivate)
            throw new InvalidOperationException($"{operation}要求公开 GitHub 仓库");
        if (repository.Permissions is { Push: false })
            throw new InvalidOperationException("PAT 没有仓库写权限");
    }

    internal static void RequireMatchingBuildTarget(
        BuildIdentity identity,
        ReleaseManagerSettings settings,
        bool requireNpmPackage = false)
    {
        if (!identity.UpdateRepository.Equals(settings.Repository, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("构建仓库与发布管理器仓库不一致");
        if (!identity.UpdateChannel.Equals(settings.Channel, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("构建频道与发布管理器频道不一致");
        if (requireNpmPackage)
        {
            var npmPackage = NpmPackagePublisher.NormalisePackageName(settings.NpmPackage);
            if (!identity.UpdateNpmPackage.Equals(npmPackage, StringComparison.Ordinal))
                throw new InvalidOperationException("构建 npm 包名与发布管理器配置不一致");
        }
        if (!SemVersion.TryParse(identity.Version, out _))
            throw new InvalidOperationException("构建版本不是有效 SemVer");
    }

    public static async Task<AutomationResult> RunDeleteCurrentReleaseAsync()
    {
        var result = new AutomationResult { Mode = "delete-current-release" };
        try
        {
            var (settings, token) = await LoadRemoteConfigurationAsync();
            var buildInfoPath = Path.Combine(
                settings.ProjectDirectory, "dist", "_internal", "build-info.json");
            var identity = JsonSerializer.Deserialize<BuildIdentity>(
                await File.ReadAllTextAsync(buildInfoPath), JsonOptions)
                ?? throw new InvalidOperationException("构建身份 JSON 无效");
            RequireMatchingBuildTarget(identity, settings);
            var tag = $"v{identity.Version}";
            using var github = new GitHubReleaseService(settings.Repository, token);
            var release = await github.GetReleaseByTagAsync(tag)
                ?? throw new InvalidOperationException($"远程 Release 不存在: {tag}");
            var publisher = new ReleasePublisher(github);
            await publisher.DeleteVersionAsync(release, settings.Channel);
            var feed = await publisher.LoadFeedAsync(settings.Channel);
            if (feed.Latest?.Tag == tag)
                throw new InvalidOperationException("删除后 feed 仍指向当前 tag");
            result.Success = true;
            result.Repository = settings.Repository;
            result.Details["tag"] = tag;
            result.Details["releaseDeleted"] = true;
            result.Details["feedRebuilt"] = true;
        }
        catch (Exception error)
        {
            result.Error = error.ToString();
        }
        return result;
    }

    private static string DefaultBetaNotes(string version)
    {
        return $"""
Amber {version} 小范围公测

- 使用 GitHub Releases 自动检查和下载更新
- 支持启动检查、定时检查和远程消息弹窗
- 新增 C# WPF 发布管理器
- 修复托盘、全局快捷键和 WebView2 界面偏移问题

注意：当前安装包未进行代码签名，Windows 可能显示 SmartScreen 提示。
""";
    }

    private static void RequireArgumentError(Action operation, string scenario)
    {
        try
        {
            operation();
        }
        catch (ArgumentException)
        {
            return;
        }
        throw new InvalidOperationException($"埋点配置接受了不安全输入: {scenario}");
    }

    private static void RequireInvalidOperation(Action operation, string scenario)
    {
        try
        {
            operation();
        }
        catch (InvalidOperationException)
        {
            return;
        }
        throw new InvalidOperationException($"埋点配置接受了不安全输入: {scenario}");
    }

    private static async Task<UpdateFeed> ReadPublicFeedAsync(
        string repository,
        string channel,
        string expectedMessageId,
        TimeSpan timeout)
    {
        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(12) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("Amber-ReleaseManager-Smoke/1");
        client.DefaultRequestHeaders.CacheControl = new CacheControlHeaderValue { NoCache = true };
        var deadline = DateTimeOffset.UtcNow + timeout;
        Exception? lastError = null;
        while (DateTimeOffset.UtcNow < deadline)
        {
            try
            {
                var url = (
                    $"https://github.com/{repository}/releases/download/"
                    + $"{ReleasePublisher.FeedTag(channel)}/{ReleasePublisher.FeedAssetName}"
                    + $"?smoke={Guid.NewGuid():N}");
                var json = await client.GetStringAsync(url);
                var feed = JsonSerializer.Deserialize<UpdateFeed>(json, JsonOptions)
                    ?? throw new InvalidOperationException("公开 feed JSON 为空");
                if (feed.Message?.Id == expectedMessageId) return feed;
                lastError = new InvalidOperationException("公开 feed 尚未传播到最新消息");
            }
            catch (Exception error)
            {
                lastError = error;
            }
            await Task.Delay(1500);
        }
        throw new TimeoutException($"公开 feed 在 {timeout.TotalSeconds:0} 秒内未传播", lastError);
    }

    public static async Task WriteResultAsync(string outputPath, AutomationResult result)
    {
        var directory = Path.GetDirectoryName(Path.GetFullPath(outputPath));
        if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
        await File.WriteAllTextAsync(
            outputPath,
            JsonSerializer.Serialize(result, JsonOptions) + Environment.NewLine,
            new UTF8Encoding(false));
    }
}
