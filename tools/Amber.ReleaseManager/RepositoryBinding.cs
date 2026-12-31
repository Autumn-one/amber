namespace Amber.ReleaseManager;

public static class RepositoryBinding
{
    public static string Normalise(string? repository) =>
        (repository ?? "").Trim().Trim('/');

    public static bool Matches(string? boundRepository, string? currentRepository)
    {
        var bound = Normalise(boundRepository);
        var current = Normalise(currentRepository);
        return bound.Length > 0
            && current.Length > 0
            && bound.Equals(current, StringComparison.OrdinalIgnoreCase);
    }
}
