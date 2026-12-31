namespace Amber.ReleaseManager;

public static class ReleaseAssetReplacement
{
    public static async Task<GitHubAsset> ReplaceAsync(
        IReadOnlyCollection<GitHubAsset> currentAssets,
        string canonicalName,
        Func<string, CancellationToken, Task<GitHubAsset>> upload,
        Func<long, string, CancellationToken, Task<GitHubAsset>> rename,
        Func<long, CancellationToken, Task> delete,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(currentAssets);
        ArgumentException.ThrowIfNullOrWhiteSpace(canonicalName);
        ArgumentNullException.ThrowIfNull(upload);
        ArgumentNullException.ThrowIfNull(rename);
        ArgumentNullException.ThrowIfNull(delete);

        var canonicalAssets = currentAssets
            .Where(asset => asset.Name.Equals(canonicalName, StringComparison.OrdinalIgnoreCase))
            .ToList();
        if (canonicalAssets.Count > 1)
            throw new InvalidOperationException($"Release 中存在多个 {canonicalName} 资产，无法安全替换");

        var nonce = Guid.NewGuid().ToString("N");
        var temporaryName = $"{canonicalName}.{nonce}.tmp";
        var backupName = $"{canonicalName}.{nonce}.old";
        var staged = await upload(temporaryName, cancellationToken);
        var previous = canonicalAssets.SingleOrDefault();

        if (previous is null)
        {
            try
            {
                return await rename(staged.Id, canonicalName, cancellationToken);
            }
            catch (Exception switchError)
            {
                var cleanupError = await TryDeleteAsync(staged.Id, delete);
                if (cleanupError is not null)
                    throw new AggregateException(
                        $"切换 {canonicalName} 失败，且临时资产清理失败",
                        switchError,
                        cleanupError);
                throw new InvalidOperationException($"切换 {canonicalName} 失败", switchError);
            }
        }

        try
        {
            await rename(previous.Id, backupName, cancellationToken);
            var replacement = await rename(staged.Id, canonicalName, cancellationToken);
            await delete(previous.Id, cancellationToken);
            return replacement;
        }
        catch (Exception switchError)
        {
            var rollbackErrors = await RestorePreviousAsync(
                previous,
                staged,
                canonicalName,
                temporaryName,
                rename,
                delete);
            if (rollbackErrors.Count > 0)
                throw new AggregateException(
                    $"替换 {canonicalName} 失败，旧资产回滚不完整",
                    new[] { switchError }.Concat(rollbackErrors));
            throw new InvalidOperationException(
                $"替换 {canonicalName} 失败，旧资产已恢复",
                switchError);
        }
    }

    private static async Task<List<Exception>> RestorePreviousAsync(
        GitHubAsset previous,
        GitHubAsset staged,
        string canonicalName,
        string temporaryName,
        Func<long, string, CancellationToken, Task<GitHubAsset>> rename,
        Func<long, CancellationToken, Task> delete)
    {
        var errors = new List<Exception>();
        try
        {
            await rename(staged.Id, temporaryName, CancellationToken.None);
        }
        catch (Exception error)
        {
            errors.Add(error);
        }

        var previousRestored = false;
        try
        {
            await rename(previous.Id, canonicalName, CancellationToken.None);
            previousRestored = true;
        }
        catch (Exception error)
        {
            errors.Add(error);
        }

        if (previousRestored)
        {
            var cleanupError = await TryDeleteAsync(staged.Id, delete);
            if (cleanupError is not null) errors.Add(cleanupError);
        }
        else
        {
            try
            {
                await rename(staged.Id, canonicalName, CancellationToken.None);
            }
            catch (Exception error)
            {
                errors.Add(error);
            }
        }
        return errors;
    }

    private static async Task<Exception?> TryDeleteAsync(
        long assetId,
        Func<long, CancellationToken, Task> delete)
    {
        try
        {
            await delete(assetId, CancellationToken.None);
            return null;
        }
        catch (Exception error)
        {
            return error;
        }
    }
}
