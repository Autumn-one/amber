export interface TriggerAdvanceEvent {
  key: string
  shiftKey: boolean
  ctrlKey: boolean
  altKey: boolean
  metaKey: boolean
  isComposing: boolean
  preventDefault: () => void
}

export function shouldAdvanceTriggerToOutput(event: TriggerAdvanceEvent): boolean {
  return (event.key === 'Enter' || event.key === 'Tab')
    && !event.shiftKey
    && !event.ctrlKey
    && !event.altKey
    && !event.metaKey
    && !event.isComposing
}

export async function advanceTriggerToOutput(
  event: TriggerAdvanceEvent,
  focusOutput: () => void | Promise<void>,
): Promise<boolean> {
  if (!shouldAdvanceTriggerToOutput(event)) return false

  event.preventDefault()
  await focusOutput()
  return true
}
