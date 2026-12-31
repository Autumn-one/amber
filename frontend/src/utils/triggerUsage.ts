export function triggerUsageCount(trigger: {
  trigger: string; triggers?: string[]; triggerMode?: string;
  word?: boolean; left_word?: boolean; right_word?: boolean
}, stats: Record<string, { count: number }>): number | null {
  // Espanso records the actual input (including word separators), not match IDs.
  // Regex and word matches therefore cannot be attributed reliably to a row.
  if (trigger.triggerMode === 'regex' || trigger.word || trigger.left_word || trigger.right_word) return null
  const aliases = trigger.triggers?.length ? trigger.triggers : [trigger.trigger]
  return [...new Set(aliases)].reduce((total, alias) => total + (stats[alias]?.count || 0), 0)
}
