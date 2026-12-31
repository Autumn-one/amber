namespace Amber.ReleaseManager;

public static class ReleasePublicationTransaction
{
    public static async Task<GitHubRelease> CompleteAsync(
        Func<CancellationToken, Task> prepareDraft,
        Func<CancellationToken, Task<GitHubRelease>> publish,
        Func<GitHubRelease, CancellationToken, Task<GitHubRelease>> complete,
        Func<CancellationToken, Task> restoreDraft,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(prepareDraft);
        ArgumentNullException.ThrowIfNull(publish);
        ArgumentNullException.ThrowIfNull(complete);
        ArgumentNullException.ThrowIfNull(restoreDraft);

        await prepareDraft(cancellationToken);
        try
        {
            var published = await publish(cancellationToken);
            return await complete(published, cancellationToken);
        }
        catch (Exception publishError)
        {
            try
            {
                await restoreDraft(CancellationToken.None);
            }
            catch (Exception rollbackError)
            {
                throw new AggregateException(
                    "版本发布失败，且 Release 无法恢复为草稿",
                    publishError,
                    rollbackError);
            }
            throw new InvalidOperationException(
                "版本发布失败，Release 已恢复为草稿",
                publishError);
        }
    }
}
