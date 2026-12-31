export const QUICK_ADD_ROUTE = '/quick-add'
export const QUICK_ADD_SHOWN_EVENT = 'amber:quick-add-shown'

export async function restoreQuickAddRoute(
  currentPath: string,
  replace: (path: string) => unknown | Promise<unknown>,
): Promise<boolean> {
  if (currentPath === QUICK_ADD_ROUTE) return false
  await replace(QUICK_ADD_ROUTE)
  return true
}
