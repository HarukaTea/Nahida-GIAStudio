import { h, type VNode } from 'vue'
function inline(text: string): (VNode | string)[] {
  const result: (VNode | string)[] = []
  let last = 0
  for (const m of text.matchAll(/(!?\[[^\]]*\]\([^)]+\)|\*\*[^*]+\*\*|`[^`]+`)/g)) {
    const t = m[0]
    result.push(text.slice(last, m.index))
    last = m.index! + t.length
    if (t.startsWith('**')) result.push(h('strong', t.slice(2, -2)))
    else if (t.startsWith('`')) result.push(h('code', t.slice(1, -1)))
    else {
      const [, image, label, url] = t.match(/^(!?)\[([^\]]*)\]\(([^)]+)\)$/)!
      if (!/^(https:\/\/|images\/|[^:/\\]+\.md$)/.test(url)) result.push(t)
      else {
        const href = url.startsWith('https://') ? url : '/tutorial/' + url
        result.push(
          image
            ? h('img', { src: href, alt: label })
            : h('a', { href, target: '_blank', rel: 'noreferrer' }, label),
        )
      }
    }
  }
  result.push(text.slice(last))
  return result
}
export function markdown(text: string): VNode[] {
  const lines = text.split(/\r?\n/),
    blocks: VNode[] = []
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (!line.trim()) continue
    if (line.startsWith('```')) {
      const body = []
      while (++i < lines.length && !lines[i].startsWith('```')) body.push(lines[i])
      blocks.push(h('pre', h('code', body.join('\n'))))
      continue
    }
    if (line.startsWith('|')) {
      const rows: VNode[] = []
      while (i < lines.length && lines[i].startsWith('|')) {
        const cells = lines[i++].split('|').slice(1, -1)
        if (!cells.every((c) => /^\s*:?-+:?\s*$/.test(c)))
          rows.push(
            h(
              'tr',
              cells.map((c) => h(rows.length ? 'td' : 'th', inline(c.trim()))),
            ),
          )
      }
      i--
      blocks.push(h('table', h('tbody', rows)))
      continue
    }
    const heading = line.match(/^(#{1,3}) (.+)/)
    if (heading) blocks.push(h('h' + heading[1].length, inline(heading[2])))
    else if (line.startsWith('> ')) blocks.push(h('blockquote', inline(line.slice(2))))
    else blocks.push(h('p', inline(line)))
  }
  return blocks
}
