type UnknownRecord = Record<string, unknown>

const VARIABLE_MULTILINE_FIELDS = [
  ['choices', '_choicesText'],
  ['values', '_valuesText'],
  ['args', '_argsText'],
] as const

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function toMultilineText(value: unknown[]): string {
  return value.map(item => String(item)).join('\n')
}

export function hydrateVariableTemporaryFields(variables: unknown): void {
  if (!Array.isArray(variables)) return

  for (const variable of variables) {
    if (!isRecord(variable) || !isRecord(variable.params)) continue

    for (const [sourceField, temporaryField] of VARIABLE_MULTILINE_FIELDS) {
      const sourceValue = variable.params[sourceField]
      if (Array.isArray(sourceValue)) {
        variable.params[temporaryField] = toMultilineText(sourceValue)
      }
    }
  }
}

export function hydrateFormFieldTemporaryValues(formFields: unknown): void {
  if (!isRecord(formFields)) return

  for (const field of Object.values(formFields)) {
    if (!isRecord(field) || !Array.isArray(field.values)) continue
    field._valuesText = toMultilineText(field.values)
  }
}
