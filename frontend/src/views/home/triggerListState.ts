export interface FilterableTrigger {
  trigger?: string
  triggers?: string[]
  replace?: string
  label?: string
  file_name?: string
  html?: string
  markdown?: string
  form_layout?: string
  image_path?: string
  search_terms?: string[]
  comment?: string
  tags?: string[]
  tag_ids?: string[]
}

function includesKeyword(value: unknown, keyword: string): boolean {
  return typeof value === 'string' && value.toLowerCase().includes(keyword)
}

export function filterVisibleTriggers<T extends FilterableTrigger>(
  triggers: readonly T[],
  keyword: string,
  selectedTagId: string,
): T[] {
  const normalizedKeyword = keyword.trim().toLowerCase()

  return triggers.filter((trigger) => {
    if (selectedTagId && !trigger.tag_ids?.includes(selectedTagId)) return false
    if (!normalizedKeyword) return true

    return includesKeyword(trigger.trigger, normalizedKeyword)
      || trigger.triggers?.some(alias => includesKeyword(alias, normalizedKeyword)) === true
      || includesKeyword(trigger.replace, normalizedKeyword)
      || [trigger.label, trigger.file_name, trigger.markdown, trigger.form_layout,
        trigger.image_path, trigger.comment, trigger.html?.replace(/<[^>]*>/g, '')]
        .some(value => includesKeyword(value, normalizedKeyword))
      || trigger.search_terms?.some(term => includesKeyword(term, normalizedKeyword)) === true
      || trigger.tags?.some(tag => includesKeyword(tag, normalizedKeyword)) === true
  })
}

export function getVisibleRangeIndices(
  anchorIndex: number,
  currentIndex: number,
  visibleLength: number,
): number[] {
  if (!Number.isInteger(anchorIndex) || !Number.isInteger(currentIndex)) return []
  if (!Number.isInteger(visibleLength) || visibleLength <= 0) return []
  if (anchorIndex < 0 || currentIndex < 0) return []
  if (anchorIndex >= visibleLength || currentIndex >= visibleLength) return []
  if (anchorIndex === currentIndex) return []

  const start = Math.min(anchorIndex, currentIndex)
  const end = Math.max(anchorIndex, currentIndex)
  return Array.from({ length: end - start + 1 }, (_, offset) => start + offset)
}
