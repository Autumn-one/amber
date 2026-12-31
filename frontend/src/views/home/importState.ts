export type ImportSource = 'file' | 'url'

export function getImportInputKey(
  source: ImportSource,
  url: string,
  filePath: string,
): string {
  const value = source === 'url' ? url.trim() : filePath.trim()
  return `${source}\u0000${value}`
}
