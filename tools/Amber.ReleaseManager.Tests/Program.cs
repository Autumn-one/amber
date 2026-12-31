using Amber.ReleaseManager;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;

foreach (var canonicalName in new[]
         {
             ReleasePublisher.FeedAssetName,
             ReleasePublisher.TelemetryAssetName,
         })
{
    await ReplacementTests.RunAsync(canonicalName);
}

ManifestTests.Run();
TelemetryConfigurationTests.Run();
await PublicationTransactionTests.RunAsync();
MessageTests.Run();
await NpmPackageTests.RunAsync();

Console.WriteLine("Release asset replacement tests passed");

internal static class TelemetryConfigurationTests
{
    public static void Run()
    {
        Assert(
            ReleasePublisher.TelemetryTag(" BETA ") == "telemetry-config-amber-beta",
            "telemetry release tag changed");

        var configuration = ReleasePublisher.CreateTelemetryConfiguration(
            "beta",
            true,
            "https://telemetry.example.com:8787",
            "ingest-token",
            new string('a', 64),
            revision: "test-revision",
            generation: 123);
        var content = JsonSerializer.Serialize(configuration);
        var parsed = ReleasePublisher.ParseTelemetryConfiguration(content, "beta");
        Assert(
            parsed.Schema == 2
            && parsed.AppId == ReleasePublisher.TelemetryAppId
            && parsed.Channel == "beta"
            && parsed.Generation == 123
            && parsed.ServiceUrl == configuration.ServiceUrl
            && parsed.IngestToken == configuration.IngestToken,
            "schema 2 telemetry configuration did not round-trip");

        ExpectFailure(content.Replace("\"amber\"", "\"other-app\""), "beta");
        ExpectFailure(content.Replace("\"beta\"", "\"stable\""), "beta");
        ExpectFailure(content.Replace("\"generation\":123", "\"generation\":0"), "beta");
        ExpectFailure(content.Replace("\"schema\":2", "\"schema\":1"), "beta");
    }

    private static void ExpectFailure(string content, string channel)
    {
        try
        {
            _ = ReleasePublisher.ParseTelemetryConfiguration(content, channel);
        }
        catch (InvalidOperationException)
        {
            return;
        }
        throw new InvalidOperationException("invalid telemetry configuration was accepted");
    }

    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}

internal static class ManifestTests
{
    public static void Run()
    {
        AssertChannel("stable", "stable");
        AssertChannel("beta", "beta");
        ExpectFailure("{invalid");
        ExpectFailure("{\"schema\":1,\"channel\":\"nightly\"}");
    }

    private static void AssertChannel(string channel, string expected)
    {
        var content = $"{{\"schema\":1,\"channel\":\"{channel}\"}}";
        if (ReleasePublisher.ParseReleaseChannel(content) != expected)
            throw new InvalidOperationException($"manifest channel failed: {channel}");
    }

    private static void ExpectFailure(string content)
    {
        try
        {
            _ = ReleasePublisher.ParseReleaseChannel(content);
        }
        catch (InvalidOperationException)
        {
            return;
        }
        throw new InvalidOperationException("invalid manifest channel was accepted");
    }
}

internal static class PublicationTransactionTests
{
    public static async Task RunAsync()
    {
        await CompletesInSafeOrderAsync();
        await RestoresDraftAfterPublishFailureAsync();
        await RestoresDraftAfterCompletionFailureAsync();
        await ReportsRollbackFailureAsync();

        var url = ReleasePublisher.TaggedAssetUrl(
            "example/amber",
            "v1.2.3-beta.1",
            "Amber-Setup-1.2.3-beta.1.exe");
        Assert(ReleasePublisher.IsTaggedAssetUrl(
            url,
            "example/amber",
            "v1.2.3-beta.1",
            "Amber-Setup-1.2.3-beta.1.exe"), "prebuilt tagged URL is invalid");
    }

    private static async Task CompletesInSafeOrderAsync()
    {
        var operations = new List<string>();
        var result = await ReleasePublicationTransaction.CompleteAsync(
            _ => RecordAsync(operations, "manifest"),
            _ => RecordReleaseAsync(operations, "publish"),
            (release, _) => RecordReleaseAsync(operations, "feed", release),
            _ => RecordAsync(operations, "restore"));
        Assert(result.Id == 7, "publication result changed");
        Assert(operations.SequenceEqual(["manifest", "publish", "feed"]),
            $"unsafe publication order: {string.Join(",", operations)}");
    }

    private static async Task RestoresDraftAfterPublishFailureAsync()
    {
        var operations = new List<string>();
        await ExpectFailureAsync(() => ReleasePublicationTransaction.CompleteAsync(
            _ => RecordAsync(operations, "manifest"),
            _ => throw new InvalidOperationException("publish failed"),
            (release, _) => Task.FromResult(release),
            _ => RecordAsync(operations, "restore")));
        Assert(operations.SequenceEqual(["manifest", "restore"]),
            "publish failure did not restore draft");
    }

    private static async Task RestoresDraftAfterCompletionFailureAsync()
    {
        var operations = new List<string>();
        await ExpectFailureAsync(() => ReleasePublicationTransaction.CompleteAsync(
            _ => RecordAsync(operations, "manifest"),
            _ => RecordReleaseAsync(operations, "publish"),
            (_, _) => throw new InvalidOperationException("feed failed"),
            _ => RecordAsync(operations, "restore")));
        Assert(operations.SequenceEqual(["manifest", "publish", "restore"]),
            "completion failure did not restore draft");
    }

    private static async Task ReportsRollbackFailureAsync()
    {
        try
        {
            await ReleasePublicationTransaction.CompleteAsync(
                _ => Task.CompletedTask,
                _ => Task.FromException<GitHubRelease>(new InvalidOperationException("publish failed")),
                (release, _) => Task.FromResult(release),
                _ => Task.FromException(new InvalidOperationException("restore failed")));
        }
        catch (AggregateException)
        {
            return;
        }
        throw new InvalidOperationException("rollback failure was not reported");
    }

    private static Task RecordAsync(List<string> operations, string operation)
    {
        operations.Add(operation);
        return Task.CompletedTask;
    }

    private static Task<GitHubRelease> RecordReleaseAsync(
        List<string> operations,
        string operation,
        GitHubRelease? release = null)
    {
        operations.Add(operation);
        return Task.FromResult(release ?? new GitHubRelease { Id = 7 });
    }

    private static async Task ExpectFailureAsync(Func<Task> operation)
    {
        try
        {
            await operation();
        }
        catch (InvalidOperationException)
        {
            return;
        }
        throw new InvalidOperationException("publication operation unexpectedly succeeded");
    }

    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}

internal static class MessageTests
{
    public static void Run()
    {
        var original = new ReleaseMessage
        {
            Id = "message-id",
            Title = "title",
            Body = "body",
            Level = "warning",
            PublishedAt = "2026-01-01T00:00:00Z",
            ExpiresAt = "2026-01-02T00:00:00Z",
        };
        var copy = ReleasePublisher.CopyReleaseMessage(original)
            ?? throw new InvalidOperationException("message copy is null");
        if (ReferenceEquals(original, copy)
            || !ReleasePublisher.ReleaseMessagesEqual(original, copy)
            || !ReleasePublisher.ReleaseMessagesEqual(null, null)
            || ReleasePublisher.ReleaseMessagesEqual(original, null))
            throw new InvalidOperationException("feed message snapshot failed");
        copy.Title = "changed";
        if (original.Title != "title")
            throw new InvalidOperationException("feed message snapshot shares mutable state");
    }
}

internal static class NpmPackageTests
{
    public static async Task RunAsync()
    {
        Assert(NpmPackagePublisher.TagForChannel("beta") == "beta",
            "beta npm tag changed");
        Assert(NpmPackagePublisher.TagForChannel("stable") == "latest",
            "stable npm tag must use latest");
        ExpectInvalidPackage("@scoped/package");
        Assert(NpmPackagePublisher.NormalisePackageName("Uppercase") == "uppercase",
            "npm package name was not normalised to lowercase");

        var root = Path.Combine(Path.GetTempPath(), $"amber-npm-test-{Guid.NewGuid():N}");
        try
        {
            var version = "0.2.0-beta.1";
            var installerDirectory = Path.Combine(root, "release");
            Directory.CreateDirectory(installerDirectory);
            var installerPath = Path.Combine(
                installerDirectory, $"Amber-Setup-{version}.exe");
            var installerBytes = new byte[] { 1, 2, 3, 4, 5 };
            File.WriteAllBytes(installerPath, installerBytes);

            var prepared = NpmPackagePublisher.PreparePackage(
                root,
                "example/amber",
                "beta",
                "example-amber-updates",
                version,
                $"{version}+gabc123",
                installerPath);

            Assert(
                prepared.DirectoryPath == Path.Combine(
                    root, "release", "npm", "example-amber-updates"),
                "npm staging directory changed");
            Assert(
                prepared.Distribution.Url ==
                "https://unpkg.com/example-amber-updates@0.2.0-beta.1/" +
                "Amber-Setup-0.2.0-beta.1.exe",
                "unpkg installer URL changed");
            Assert(
                File.ReadAllBytes(Path.Combine(
                    prepared.DirectoryPath,
                    "Amber-Setup-0.2.0-beta.1.exe")).SequenceEqual(installerBytes),
                "npm installer copy changed");

            using var packageJson = JsonDocument.Parse(File.ReadAllText(
                Path.Combine(prepared.DirectoryPath, "package.json")));
            var packageRoot = packageJson.RootElement;
            Assert(packageRoot.GetProperty("name").GetString() == "example-amber-updates",
                "npm package name missing");
            Assert(packageRoot.GetProperty("version").GetString() == version,
                "npm package version must match Amber");
            Assert(packageRoot.GetProperty("publishConfig").GetProperty("tag").GetString() == "beta",
                "npm publish tag missing");

            var manifest = JsonSerializer.Deserialize<NpmUpdateManifest>(
                File.ReadAllText(Path.Combine(prepared.DirectoryPath, "manifest.json")))
                ?? throw new InvalidOperationException("npm manifest did not deserialize");
            Assert(manifest.Version == version
                && manifest.NpmPackage == "example-amber-updates"
                && manifest.NpmVersion == version
                && manifest.Size == installerBytes.Length,
                "npm manifest identity changed");

            var installerJson = JsonSerializer.Serialize(new UpdateInstaller
            {
                Name = manifest.File,
                Url = "https://github.com/example/amber/releases/download/" +
                    $"v{version}/{manifest.File}",
                Sha256 = manifest.Sha256,
                Size = manifest.Size,
                Npm = prepared.Distribution,
            });
            var installerCopy = JsonSerializer.Deserialize<UpdateInstaller>(installerJson)
                ?? throw new InvalidOperationException("update installer did not deserialize");
            Assert(installerCopy.Npm?.Package == "example-amber-updates"
                && installerCopy.Npm.Url == prepared.Distribution.Url,
                "feed npm distribution round-trip failed");

            using var http = new HttpClient(new ExistingNpmPackageHandler(
                prepared.Manifest,
                installerBytes));
            using var publisher = new NpmPackagePublisher(http);
            var reused = await publisher.PublishAndVerifyAsync(
                root,
                "example/amber",
                "beta",
                "example-amber-updates",
                version,
                $"{version}+gabc123",
                installerPath);
            Assert(reused.Package == prepared.Distribution.Package
                && reused.Version == version
                && reused.Url == prepared.Distribution.Url,
                "existing verified npm package was not reused");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    private static void ExpectInvalidPackage(string package)
    {
        try
        {
            _ = NpmPackagePublisher.NormalisePackageName(package);
        }
        catch (ArgumentException)
        {
            return;
        }
        throw new InvalidOperationException($"invalid npm package was accepted: {package}");
    }

    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}

internal sealed class ExistingNpmPackageHandler : HttpMessageHandler
{
    private readonly string _manifest;
    private readonly byte[] _installer;

    public ExistingNpmPackageHandler(NpmUpdateManifest manifest, byte[] installer)
    {
        _manifest = JsonSerializer.Serialize(manifest);
        _installer = installer;
    }

    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        var uri = request.RequestUri
            ?? throw new InvalidOperationException("npm test request URI is missing");
        HttpResponseMessage response;
        if (uri.Host.Equals("registry.npmjs.org", StringComparison.OrdinalIgnoreCase))
        {
            response = new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent("{}", Encoding.UTF8, "application/json"),
            };
        }
        else if (uri.AbsolutePath.EndsWith("/manifest.json", StringComparison.Ordinal))
        {
            response = new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(_manifest, Encoding.UTF8, "application/json"),
            };
        }
        else if (uri.AbsolutePath.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
        {
            response = new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(_installer),
            };
        }
        else
        {
            response = new HttpResponseMessage(HttpStatusCode.NotFound);
        }
        response.RequestMessage = request;
        return Task.FromResult(response);
    }
}

internal static class ReplacementTests
{
    public static async Task RunAsync(string canonicalName)
    {
        await ReplacesExistingAssetAsync(canonicalName);
        await CreatesMissingAssetAsync(canonicalName);
        await PreservesExistingAssetWhenUploadFailsAsync(canonicalName);
        await PreservesExistingAssetWhenBackupRenameFailsAsync(canonicalName);
        await PreservesExistingAssetWhenCanonicalRenameFailsAsync(canonicalName);
        await PreservesExistingAssetWhenCleanupFailsAsync(canonicalName);
    }

    private static async Task ReplacesExistingAssetAsync(string canonicalName)
    {
        var store = new FakeAssetStore();
        var previous = store.Add(canonicalName);

        var replacement = await ReplaceAsync(store, canonicalName);

        Assert(replacement.Id != previous.Id, "replacement must use the staged asset");
        AssertCanonical(store, canonicalName, replacement.Id);
        Assert(store.Assets.Count == 1, "successful replacement must clean the old asset");
        Assert(store.Operations[0].StartsWith("upload:", StringComparison.Ordinal),
            "new content must upload before any canonical rename");
    }

    private static async Task CreatesMissingAssetAsync(string canonicalName)
    {
        var store = new FakeAssetStore();

        var replacement = await ReplaceAsync(store, canonicalName);

        AssertCanonical(store, canonicalName, replacement.Id);
        Assert(store.Assets.Count == 1, "first publication must leave one canonical asset");
    }

    private static async Task PreservesExistingAssetWhenUploadFailsAsync(string canonicalName)
    {
        var store = new FakeAssetStore { FailUpload = true };
        var previous = store.Add(canonicalName);

        await ExpectFailureAsync(() => ReplaceAsync(store, canonicalName));

        AssertCanonical(store, canonicalName, previous.Id);
        Assert(store.Assets.Count == 1, "upload failure must not create remote assets");
    }

    private static async Task PreservesExistingAssetWhenBackupRenameFailsAsync(string canonicalName)
    {
        var store = new FakeAssetStore();
        var previous = store.Add(canonicalName);
        store.FailRenameCalls.Add(1);

        await ExpectFailureAsync(() => ReplaceAsync(store, canonicalName));

        AssertCanonical(store, canonicalName, previous.Id);
        Assert(store.Assets.Count == 1, "backup rename failure must clean the staged asset");
    }

    private static async Task PreservesExistingAssetWhenCanonicalRenameFailsAsync(string canonicalName)
    {
        var store = new FakeAssetStore();
        var previous = store.Add(canonicalName);
        store.FailRenameCalls.Add(2);

        await ExpectFailureAsync(() => ReplaceAsync(store, canonicalName));

        AssertCanonical(store, canonicalName, previous.Id);
        Assert(store.Assets.Count == 1, "canonical rename failure must clean the staged asset");
    }

    private static async Task PreservesExistingAssetWhenCleanupFailsAsync(string canonicalName)
    {
        var store = new FakeAssetStore();
        var previous = store.Add(canonicalName);
        store.FailDeleteCalls.Add(1);

        await ExpectFailureAsync(() => ReplaceAsync(store, canonicalName));

        AssertCanonical(store, canonicalName, previous.Id);
        Assert(store.Assets.Count == 1, "cleanup failure must roll back and remove the staged asset");
    }

    private static Task<GitHubAsset> ReplaceAsync(FakeAssetStore store, string canonicalName)
    {
        return ReleaseAssetReplacement.ReplaceAsync(
            store.Snapshot(),
            canonicalName,
            store.UploadAsync,
            store.RenameAsync,
            store.DeleteAsync);
    }

    private static async Task ExpectFailureAsync(Func<Task> operation)
    {
        try
        {
            await operation();
        }
        catch
        {
            return;
        }
        throw new InvalidOperationException("operation unexpectedly succeeded");
    }

    private static void AssertCanonical(FakeAssetStore store, string name, long expectedId)
    {
        var canonical = store.Assets
            .Where(asset => asset.Name.Equals(name, StringComparison.OrdinalIgnoreCase))
            .ToList();
        Assert(canonical.Count == 1, $"expected exactly one canonical {name} asset");
        Assert(canonical[0].Id == expectedId, $"canonical {name} asset identity changed unexpectedly");
        Assert(store.Assets.All(asset => !asset.Name.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase)
            && !asset.Name.EndsWith(".old", StringComparison.OrdinalIgnoreCase)),
            "temporary or backup assets were not cleaned");
    }

    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}

internal sealed class FakeAssetStore
{
    private readonly Dictionary<long, GitHubAsset> _assets = [];
    private long _nextId = 1;
    private int _renameCalls;
    private int _deleteCalls;

    public bool FailUpload { get; set; }
    public HashSet<int> FailRenameCalls { get; } = [];
    public HashSet<int> FailDeleteCalls { get; } = [];
    public IReadOnlyCollection<GitHubAsset> Assets => _assets.Values.ToList();
    public List<string> Operations { get; } = [];

    public GitHubAsset Add(string name)
    {
        var asset = new GitHubAsset { Id = _nextId++, Name = name, Size = 1 };
        _assets.Add(asset.Id, asset);
        return asset;
    }

    public IReadOnlyCollection<GitHubAsset> Snapshot() => Assets;

    public Task<GitHubAsset> UploadAsync(string name, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        Operations.Add($"upload:{name}");
        if (FailUpload) throw new InvalidOperationException("injected upload failure");
        return Task.FromResult(Add(name));
    }

    public Task<GitHubAsset> RenameAsync(
        long assetId,
        string name,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        _renameCalls++;
        Operations.Add($"rename:{assetId}:{name}");
        if (FailRenameCalls.Remove(_renameCalls))
            throw new InvalidOperationException($"injected rename failure {_renameCalls}");
        if (!_assets.TryGetValue(assetId, out var asset))
            throw new InvalidOperationException($"asset not found: {assetId}");
        if (_assets.Values.Any(item => item.Id != assetId
            && item.Name.Equals(name, StringComparison.OrdinalIgnoreCase)))
            throw new InvalidOperationException($"duplicate asset name: {name}");
        asset.Name = name;
        return Task.FromResult(asset);
    }

    public Task DeleteAsync(long assetId, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        _deleteCalls++;
        Operations.Add($"delete:{assetId}");
        if (FailDeleteCalls.Remove(_deleteCalls))
            throw new InvalidOperationException($"injected delete failure {_deleteCalls}");
        _assets.Remove(assetId);
        return Task.CompletedTask;
    }
}
