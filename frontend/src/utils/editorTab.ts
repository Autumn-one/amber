export function handleEditorTab(cm: any, expandTracked: (editor: any) => unknown): void {
  if (!cm.somethingSelected() && ['xml', 'htmlmixed', 'css', 'less', 'scss', 'vue'].includes(cm.getMode().name)) {
    const before = cm.getValue()
    try {
      // The tracker checks the syntax context. Unconditional extraction treats
      // prose and attribute values as abbreviations and must not handle Tab.
      expandTracked(cm)
    } catch { /* Fall back to indentation when the plugin cannot expand. */ }
    if (cm.getValue() !== before) return
  }
  if (cm.somethingSelected()) cm.indentSelection('add')
  else cm.replaceSelection(cm.getOption('indentWithTabs') ? '\t' : ' '.repeat(cm.getOption('indentUnit') || 4), 'end')
}
