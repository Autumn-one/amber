export function resolveSettingsSection<T extends string>(
  requestedSection: unknown,
  validSections: readonly T[],
  fallback: T,
): T {
  if (typeof requestedSection !== 'string') return fallback
  return validSections.includes(requestedSection as T)
    ? requestedSection as T
    : fallback
}
