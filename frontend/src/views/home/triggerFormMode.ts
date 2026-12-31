export type TriggerFormViewMode = 'simple' | 'full'

export interface SimpleSaveShortcutEvent {
  key: string
  ctrlKey: boolean
  shiftKey: boolean
  altKey: boolean
  metaKey: boolean
}
export const TRIGGER_FORM_VIEW_MODE_STORAGE_KEY = 'amber.trigger-form-view-mode'

export interface TriggerFormModeSnapshot {
  triggerMode?: string
  outputType?: string
  vars?: unknown[]
  tag_ids?: unknown[]
  search_terms?: unknown[]
  form_fields?: Record<string, unknown>
  label?: unknown
  comment?: unknown
  uppercase_style?: unknown
  force_mode?: unknown
  filter_title?: unknown
  filter_exec?: unknown
  filter_class?: unknown
  mode?: unknown
  paragraph?: unknown
  word?: unknown
  left_word?: unknown
  right_word?: unknown
  propagate_case?: unknown
}

function hasText(value: unknown): boolean {
  return typeof value === 'string' && value.trim().length > 0
}

function hasItems(value: unknown): boolean {
  return Array.isArray(value) && value.length > 0
}

function hasSupportedForceMode(value: unknown): boolean {
  return value === undefined
    || value === null
    || value === ''
    || value === 'clipboard'
    || value === 'keys'
}

export function normalizeMultipleTriggers(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter(
    (trigger): trigger is string => typeof trigger === 'string' && trigger.trim().length > 0,
  )
}

export function isSimpleTriggerFormCompatible(form: TriggerFormModeSnapshot): boolean {
  if (form.triggerMode !== 'single' || form.outputType !== 'replace') return false
  if (hasItems(form.vars) || hasItems(form.tag_ids) || hasItems(form.search_terms)) return false
  if (form.form_fields && Object.keys(form.form_fields).length > 0) return false
  if (!hasSupportedForceMode(form.force_mode)) return false

  const advancedText = [
    form.label,
    form.comment,
    form.uppercase_style,
    form.filter_title,
    form.filter_exec,
    form.filter_class,
  ]
  if (advancedText.some(hasText)) return false

  if (hasText(form.mode) && form.mode !== 'text/plain') return false
  return ![
    form.paragraph,
    form.word,
    form.left_word,
    form.right_word,
    form.propagate_case,
  ].some(Boolean)
}

export function resolveTriggerFormViewMode(
  preferredMode: TriggerFormViewMode,
  form: TriggerFormModeSnapshot,
): TriggerFormViewMode {
  return isSimpleTriggerFormCompatible(form) ? preferredMode : 'full'
}

export function isSimpleSaveShortcut(event: SimpleSaveShortcutEvent): boolean {
  return event.key === 'Enter'
    && event.ctrlKey
    && !event.shiftKey
    && !event.altKey
    && !event.metaKey
}

export interface ControlGestureEvent {
  key: string
  code: string
  repeat: boolean
  ctrlKey: boolean
  shiftKey: boolean
  altKey: boolean
  metaKey: boolean
}

export class StandaloneControlGesture {
  private armedCode: string | null = null
  private chorded = false

  keydown(event: ControlGestureEvent, active: boolean): void {
    if (!active) {
      this.cancel()
      return
    }

    if (event.key === 'Control') {
      if (event.repeat || this.chorded) return
      if (event.shiftKey || event.altKey || event.metaKey) {
        this.armedCode = null
        this.chorded = true
        return
      }
      if (this.armedCode && this.armedCode !== event.code) {
        this.armedCode = null
        this.chorded = true
        return
      }
      this.armedCode = event.code
      return
    }

    if (this.armedCode || event.ctrlKey) {
      this.armedCode = null
      this.chorded = true
    }
  }

  keyup(event: ControlGestureEvent, active: boolean): boolean {
    if (event.key !== 'Control') return false
    const shouldToggle = active
      && !this.chorded
      && this.armedCode === event.code
      && !event.shiftKey
      && !event.altKey
      && !event.metaKey
    this.cancel()
    return shouldToggle
  }

  cancel(): void {
    this.armedCode = null
    this.chorded = false
  }
}
