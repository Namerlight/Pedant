// Marks checked dialogue with ProseMirror decorations, which don't change saved text or undo
// history. Only low-similarity quotes are visibly highlighted; the Feedback panel lists all.
import { Extension } from '@tiptap/core'
import { EditorState, Plugin, PluginKey } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'

const lowSimilarityThreshold = 0.9

export type HighlightedQuote = {
  from: number
  to: number
  speaker: string | null
  score: number | null
}

// Replaces the highlights between from and to (one paragraph) with the given quotes.
export type HighlightUpdate = { from: number; to: number; quotes: HighlightedQuote[] }

export const dialogueHighlightKey = new PluginKey<DecorationSet>('dialogueHighlight')

// Usage: editor.view.dispatch(editor.state.tr.setMeta(dialogueHighlightKey, update))
export const DialogueHighlight = Extension.create({
  name: 'dialogueHighlight',
  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: dialogueHighlightKey,
        state: {
          init: () => DecorationSet.empty,
          apply(tr, highlights) {
            // Keep highlights attached to their text as the user edits around them.
            // A highlight whose text is deleted disappears.
            highlights = highlights.map(tr.mapping, tr.doc)
            const update: HighlightUpdate | undefined = tr.getMeta(dialogueHighlightKey)
            if (!update) return highlights
            const added = update.quotes.map((quote) => {
              const isLowSimilarity =
                quote.score !== null && quote.score < lowSimilarityThreshold
              return Decoration.inline(
                quote.from,
                quote.to,
                {
                  class: isLowSimilarity ? 'dialogue-highlight' : 'dialogue-quote'
                },
                { speaker: quote.speaker, score: quote.score }
              )
            })
            return highlights.remove(highlights.find(update.from, update.to)).add(tr.doc, added)
          }
        },
        props: {
          decorations: (state) => dialogueHighlightKey.getState(state)
        }
      })
    ]
  }
})

// Every attributed quote in document order, including quotes without a visible highlight.
export function listHighlights(state: EditorState): AttributedQuote[] {
  return dialogueHighlightKey
    .getState(state)!
    .find()
    .sort((a, b) => a.from - b.from)
    .map((highlight) => ({
      text: state.doc.textBetween(highlight.from, highlight.to),
      speaker: highlight.spec.speaker,
      score: highlight.spec.score
    }))
}
