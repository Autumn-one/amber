export const QQ_GROUP_NUMBER = '111862811'
export const TELEGRAM_CHANNEL_URL = 'https://t.me/+bnRpqZXuMmE2M2Y9'
export const YOUTUBE_CHANNEL_LABEL = '油管同名频道'

export async function copyTextToClipboard(value: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value)
      return true
    }
  } catch {
    // Fall back to the selection-based copy path below.
  }

  const textarea = document.createElement('textarea')
  textarea.value = value
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()

  try {
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    textarea.remove()
  }
}
