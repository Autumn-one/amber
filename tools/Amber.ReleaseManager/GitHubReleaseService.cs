using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace Amber.ReleaseManager;

public sealed class GitHubReleaseService : IDisposable
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
        WriteIndented = true,
    };

    private readonly HttpClient _client;
    private readonly string _owner;
    private readonly string _name;

    public string Repository => $"{_owner}/{_name}";

    public GitHubReleaseService(string repository, string token)
    {
        var parts = repository.Trim().Trim('/').Split('/');
        if (parts.Length != 2 || parts.Any(part => string.IsNullOrWhiteSpace(part)))
            throw new ArgumentException("GitHub 仓库必须使用 owner/repo 格式");
        if (string.IsNullOrWhiteSpace(token)) throw new ArgumentException("GitHub PAT 不能为空");

        _owner = parts[0];
        _name = parts[1];
        var handler = new HttpClientHandler { AllowAutoRedirect = true };
        _client = new HttpClient(handler)
        {
            BaseAddress = new Uri("https://api.github.com/"),
            Timeout = Timeout.InfiniteTimeSpan,
        };
        _client.DefaultRequestHeaders.UserAgent.ParseAdd("Amber-ReleaseManager/1");
        _client.DefaultRequestHeaders.Accept.Add(
            new MediaTypeWithQualityHeaderValue("application/vnd.github+json"));
        _client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token.Trim());
        _client.DefaultRequestHeaders.Add("X-GitHub-Api-Version", "2022-11-28");
    }

    public async Task<GitHubRepository> GetRepositoryAsync(CancellationToken cancellationToken = default)
    {
        return await GetJsonAsync<GitHubRepository>(
            $"repos/{_owner}/{_name}", cancellationToken);
    }

    public async Task<List<GitHubRelease>> GetReleasesAsync(CancellationToken cancellationToken = default)
    {
        return await GetJsonAsync<List<GitHubRelease>>(
            $"repos/{_owner}/{_name}/releases?per_page=100", cancellationToken);
    }

    public async Task<bool> HasBranchCommitAsync(
        string branch,
        CancellationToken cancellationToken = default)
    {
        using var response = await _client.GetAsync(
            $"repos/{_owner}/{_name}/git/ref/heads/{Uri.EscapeDataString(branch)}",
            cancellationToken);
        if (response.StatusCode is HttpStatusCode.NotFound or HttpStatusCode.Conflict)
            return false;
        await EnsureSuccessAsync(response, cancellationToken);
        return true;
    }

    public async Task<GitHubRelease> GetReleaseAsync(long releaseId, CancellationToken cancellationToken = default)
    {
        return await GetJsonAsync<GitHubRelease>(
            $"repos/{_owner}/{_name}/releases/{releaseId}", cancellationToken);
    }

    public async Task<GitHubRelease?> GetReleaseByTagAsync(
        string tag,
        CancellationToken cancellationToken = default)
    {
        using var response = await _client.GetAsync(
            $"repos/{_owner}/{_name}/releases/tags/{Uri.EscapeDataString(tag)}",
            cancellationToken);
        if (response.StatusCode == HttpStatusCode.NotFound) return null;
        await EnsureSuccessAsync(response, cancellationToken);
        return await ReadJsonAsync<GitHubRelease>(response, cancellationToken);
    }

    public async Task<GitHubRelease> CreateReleaseAsync(
        string tag,
        string title,
        string notes,
        bool draft,
        bool prerelease,
        CancellationToken cancellationToken = default)
    {
        var payload = new
        {
            tag_name = tag,
            name = title,
            body = notes,
            draft,
            prerelease,
            generate_release_notes = false,
        };
        return await SendJsonAsync<GitHubRelease>(
            HttpMethod.Post,
            $"repos/{_owner}/{_name}/releases",
            payload,
            cancellationToken);
    }

    public async Task<GitHubRelease> UpdateReleaseAsync(
        long releaseId,
        string title,
        string notes,
        bool draft,
        bool prerelease,
        CancellationToken cancellationToken = default)
    {
        var payload = new { name = title, body = notes, draft, prerelease };
        return await SendJsonAsync<GitHubRelease>(
            HttpMethod.Patch,
            $"repos/{_owner}/{_name}/releases/{releaseId}",
            payload,
            cancellationToken);
    }

    public async Task DeleteReleaseAndTagAsync(
        GitHubRelease release,
        CancellationToken cancellationToken = default)
    {
        using (var response = await _client.DeleteAsync(
            $"repos/{_owner}/{_name}/releases/{release.Id}", cancellationToken))
        {
            await EnsureSuccessAsync(response, cancellationToken);
        }

        using var tagResponse = await _client.DeleteAsync(
            $"repos/{_owner}/{_name}/git/refs/tags/{Uri.EscapeDataString(release.TagName)}",
            cancellationToken);
        if (!IsIgnorableTagDeleteStatus(tagResponse.StatusCode))
            await EnsureSuccessAsync(tagResponse, cancellationToken);
    }

    public static bool IsIgnorableTagDeleteStatus(HttpStatusCode status)
    {
        return status is HttpStatusCode.NotFound
            or HttpStatusCode.Conflict
            or HttpStatusCode.UnprocessableEntity;
    }

    public async Task<GitHubAsset> UploadFileAsync(
        long releaseId,
        string path,
        string assetName,
        string contentType,
        CancellationToken cancellationToken = default)
    {
        await using var stream = new FileStream(
            path, FileMode.Open, FileAccess.Read, FileShare.Read, 1024 * 1024, true);
        using var content = new StreamContent(stream);
        content.Headers.ContentType = new MediaTypeHeaderValue(contentType);
        return await UploadContentAsync(releaseId, assetName, content, cancellationToken);
    }

    public async Task<GitHubAsset> UploadBytesAsync(
        long releaseId,
        string assetName,
        byte[] content,
        string contentType,
        CancellationToken cancellationToken = default)
    {
        using var body = new ByteArrayContent(content);
        body.Headers.ContentType = new MediaTypeHeaderValue(contentType);
        return await UploadContentAsync(releaseId, assetName, body, cancellationToken);
    }

    public async Task DeleteAssetAsync(long assetId, CancellationToken cancellationToken = default)
    {
        using var response = await _client.DeleteAsync(
            $"repos/{_owner}/{_name}/releases/assets/{assetId}", cancellationToken);
        if (response.StatusCode != HttpStatusCode.NotFound)
            await EnsureSuccessAsync(response, cancellationToken);
    }

    public async Task<GitHubAsset> RenameAssetAsync(
        long assetId,
        string assetName,
        CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(assetName))
            throw new ArgumentException("Release 资产名称不能为空", nameof(assetName));
        return await SendJsonAsync<GitHubAsset>(
            HttpMethod.Patch,
            $"repos/{_owner}/{_name}/releases/assets/{assetId}",
            new { name = assetName },
            cancellationToken);
    }

    public async Task<string> DownloadTextAssetAsync(
        string url,
        CancellationToken cancellationToken = default)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri) || uri.Scheme != Uri.UriSchemeHttps)
            throw new InvalidOperationException("Release 资产 URL 不安全");
        using var request = new HttpRequestMessage(HttpMethod.Get, uri);
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/octet-stream"));
        using var response = await _client.SendAsync(request, cancellationToken);
        await EnsureSuccessAsync(response, cancellationToken);
        var content = await response.Content.ReadAsStringAsync(cancellationToken);
        if (Encoding.UTF8.GetByteCount(content) > 512 * 1024)
            throw new InvalidOperationException("Release 清单超过大小限制");
        return content;
    }

    private async Task<GitHubAsset> UploadContentAsync(
        long releaseId,
        string assetName,
        HttpContent content,
        CancellationToken cancellationToken)
    {
        var uploadUrl = new Uri(
            $"https://uploads.github.com/repos/{_owner}/{_name}/releases/{releaseId}/assets" +
            $"?name={Uri.EscapeDataString(assetName)}");
        using var request = new HttpRequestMessage(HttpMethod.Post, uploadUrl) { Content = content };
        using var response = await _client.SendAsync(
            request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        await EnsureSuccessAsync(response, cancellationToken);
        return await ReadJsonAsync<GitHubAsset>(response, cancellationToken);
    }

    private async Task<T> GetJsonAsync<T>(string url, CancellationToken cancellationToken)
    {
        using var response = await _client.GetAsync(url, cancellationToken);
        await EnsureSuccessAsync(response, cancellationToken);
        return await ReadJsonAsync<T>(response, cancellationToken);
    }

    private async Task<T> SendJsonAsync<T>(
        HttpMethod method,
        string url,
        object payload,
        CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(method, url)
        {
            Content = JsonContent.Create(payload, options: JsonOptions),
        };
        using var response = await _client.SendAsync(request, cancellationToken);
        await EnsureSuccessAsync(response, cancellationToken);
        return await ReadJsonAsync<T>(response, cancellationToken);
    }

    private static async Task<T> ReadJsonAsync<T>(
        HttpResponseMessage response,
        CancellationToken cancellationToken)
    {
        var value = await response.Content.ReadFromJsonAsync<T>(JsonOptions, cancellationToken);
        return value ?? throw new InvalidOperationException("GitHub 返回了空响应");
    }

    private static async Task EnsureSuccessAsync(
        HttpResponseMessage response,
        CancellationToken cancellationToken)
    {
        if (response.IsSuccessStatusCode) return;
        var body = await response.Content.ReadAsStringAsync(cancellationToken);
        if (body.Length > 2000) body = body[..2000];
        throw new InvalidOperationException(
            $"GitHub API {(int)response.StatusCode} {response.ReasonPhrase}: {body}");
    }

    public void Dispose() => _client.Dispose();
}
