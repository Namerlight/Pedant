// Highlights prose entity inconsistencies in the editor with ProseMirror decorations.
import { Extension } from '@tiptap/core'
import { EditorState, Plugin, PluginKey } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'

export type HighlightedFact = {
  from: number
  to: number
  entity: string
  claim: string
  evidence: string
  source_title: string
  location: string
  score: number
}

export type FactHighlightUpdate = { from: number; to: number; facts: HighlightedFact[] }

export const factHighlightKey = new PluginKey<DecorationSet>('factHighlight')

export const FactHighlight = Extension.create({
  name: 'factHighlight',
  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: factHighlightKey,
        state: {
          init: () => DecorationSet.empty,
          apply(tr, highlights) {
            highlights = highlights.map(tr.mapping, tr.doc)
            const update: FactHighlightUpdate | undefined = tr.getMeta(factHighlightKey)
            if (!update) return highlights
            const added = update.facts.map((fact) =>
              Decoration.inline(
                fact.from,
                fact.to,
                { class: 'fact-highlight' },
                {
                  entity: fact.entity,
                  claim: fact.claim,
                  evidence: fact.evidence,
                  source_title: fact.source_title,
                  location: fact.location,
                  score: fact.score
                }
              )
            )
            return highlights.remove(highlights.find(update.from, update.to)).add(tr.doc, added)
          }
        },
        props: {
          decorations: (state) => factHighlightKey.getState(state)
        }
      })
    ]
  }
})

export function listFactHighlights(state: EditorState): FactInconsistency[] {
  return factHighlightKey
    .getState(state)!
    .find()
    .sort((a, b) => a.from - b.from)
    .map((highlight) => ({
      text: state.doc.textBetween(highlight.from, highlight.to),
      start: 0,
      end: highlight.to - highlight.from,
      entity: highlight.spec.entity,
      claim: highlight.spec.claim,
      evidence: highlight.spec.evidence,
      source_title: highlight.spec.source_title,
      location: highlight.spec.location,
      score: highlight.spec.score
    }))
}
