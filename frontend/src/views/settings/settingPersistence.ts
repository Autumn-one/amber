export interface BooleanSettingSaveResult {
  success: boolean
  message?: string
  error?: string
}

export interface BooleanSettingOutcome extends BooleanSettingSaveResult {
  value: boolean
}

export async function persistBooleanSetting(
  previousValue: boolean,
  newValue: boolean,
  save: (value: boolean) => Promise<BooleanSettingSaveResult>,
): Promise<BooleanSettingOutcome> {
  try {
    const result = await save(newValue)
    return {
      ...result,
      value: result.success ? newValue : previousValue,
    }
  } catch {
    return {
      success: false,
      value: previousValue,
      error: '设置失败',
    }
  }
}
