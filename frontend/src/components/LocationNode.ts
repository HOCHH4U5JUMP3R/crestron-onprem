import { defineComponent, h, type Component, type PropType, type VNode } from 'vue'
import type { Location as Loc } from '../api'
import { kindLabels as labels } from '../api'

// Rekursive Darstellung eines Eintrags mit seinen Unterpunkten
const LocationNode: Component = defineComponent({
  name: 'LocationNode',
  props: {
    node: { type: Object as PropType<Loc>, required: true },
    children: { type: Function as PropType<(id: number) => Loc[]>, required: true },
  },
  emits: ['edit', 'add', 'remove'],
  setup(props, { emit }) {
    return (): VNode => {
      const n = props.node
      const kids = props.children(n.id)
      return h('div', [
        h('span', { class: 'muted' }, labels[n.kind] + ': '),
        h('strong', n.name), ' ',
        n.kind === 'room' && (n.resource_name || n.resource_email)
          ? h('span', { class: 'muted', title: n.resource_email }, `(${n.resource_name || n.resource_email}) `)
          : null,
        n.kind !== 'room' ? h('button', { class: 'link', onClick: () => emit('add', n) }, '+ darunter') : null, ' ',
        h('button', { class: 'link', onClick: () => emit('edit', n) }, 'bearbeiten'), ' ',
        h('button', { class: 'link', style: 'color: var(--bad)', onClick: () => emit('remove', n) }, 'löschen'),
        kids.length
          ? h('ul', kids.map((k): VNode => h('li', { key: k.id }, [h(LocationNode, {
            node: k, children: props.children,
            onEdit: (x: Loc) => emit('edit', x), onAdd: (x: Loc) => emit('add', x), onRemove: (x: Loc) => emit('remove', x),
          })])))
          : null,
      ])
    }
  },
})

export default LocationNode
