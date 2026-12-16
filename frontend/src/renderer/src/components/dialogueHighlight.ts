// Highlights checked dialogue in the editor with ProseMirror decorations: they are drawn over
// the text but are not part of the document, so they don't change the saved text or undo history.
// Each highlight remembers its speaker and score, and the Feedback panel lists them all.
import { Extension } from '@tiptap/core'
import { EditorState, Plugin, PluginKey } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'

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
            const added = update.quotes.map((quote) =>
              Decoration.inline(
                quote.from,
                quote.to,
                { class: 'dialogue-highlight' },
                { speaker: quote.speaker, score: quote.score }
              )
            )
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

// Every highlighted quote in document order, with its current text.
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
