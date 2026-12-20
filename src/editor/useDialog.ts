import { ref, watch } from 'vue'
import { ui } from './useEditorStore'
export function useDialog(name: 'help' | 'mcp' | 'export' | 'update', onOpen?: () => void) {
  const dialog = ref<HTMLDialogElement>()
  watch(
    () => ui.dialog,
    (active) => {
      if (active === name) {
        dialog.value?.showModal()
        onOpen?.()
      } else if (dialog.value?.open) dialog.value.close()
    },
    { flush: 'post' },
  )
  function closed() {
    if (ui.dialog === name) ui.dialog = ''
  }
  return { dialog, closed }
}
