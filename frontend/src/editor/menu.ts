import type { Directive } from 'vue'
function position(event: Event) {
  const menu = event.currentTarget as HTMLElement
  if ((event as ToggleEvent).newState !== 'open') return
  const trigger = document.querySelector('[popovertarget="' + menu.id + '"]')
  if (!trigger) return
  const box = trigger.getBoundingClientRect()
  menu.style.left =
    Math.max(2, Math.min(box.left, innerWidth - (menu.id === 'shading-menu' ? 244 : 190))) + 'px'
  menu.style.top = box.bottom + 'px'
}
function dismiss(e: MouseEvent) {
  if (e.target instanceof Element && e.target.closest('button'))
    (e.currentTarget as HTMLElement).hidePopover()
}
function navigate(e: KeyboardEvent) {
  const menu = e.currentTarget as HTMLElement
  if (menu.id === 'shading-menu' || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return
  const buttons = [...menu.querySelectorAll('button')],
    i = buttons.indexOf(document.activeElement as HTMLButtonElement)
  e.preventDefault()
  buttons[
    e.key === 'Home'
      ? 0
      : e.key === 'End'
        ? buttons.length - 1
        : (i + (e.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length
  ]?.focus()
}
export const vMenu: Directive<HTMLElement> = {
  mounted(el) {
    el.addEventListener('beforetoggle', position)
    el.addEventListener('click', dismiss, true)
    el.addEventListener('keydown', navigate)
  },
  unmounted(el) {
    el.removeEventListener('beforetoggle', position)
    el.removeEventListener('click', dismiss, true)
    el.removeEventListener('keydown', navigate)
  },
}
