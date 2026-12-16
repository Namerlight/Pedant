// Center panel: the Tiptap rich-text editor with its toolbar on top.
import { useEffect, useRef } from 'react'
import { useEditor, EditorContent, Editor } from '@tiptap/react'
import { Node as ProseMirrorNode } from '@tiptap/pm/model'
import StarterKit from '@tiptap/starter-kit'
import TextAlign from '@tiptap/extension-text-align'
import Highlight from '@tiptap/extension-highlight'
import { LoaderCircle } from 'lucide-react'
import EditorToolbar from './EditorToolbar'
import {
  DialogueHighlight,
  dialogueHighlightKey,
  HighlightedQuote,
  HighlightUpdate,
  listHighlights
} from './dialogueHighlight'
import {
  FactHighlight,
  factHighlightKey,
  FactHighlightUpdate,
  HighlightedFact,
  listFactHighlights
} from './factHighlight'

// How long the user must stop typing before the paragraph is checked.
const typingPauseMs = 3000
// Earlier paragraphs sent along as context, so ModernBookNLP can resolve "he said" / "its" etc.
const contextParagraphs = 5

// True if the text has an opening quote mark followed later by a closing one.
function hasCompleteQuote(text: string): boolean {
  let open = false
  for (const character of text) {
    if (!open && (character === '"' || character === '“')) open = true
    else if (open && (character === '"' || character === '”')) return true
  }
  return false
}

type Props = {
  modelsReady: boolean
  onDialogue: (quotes: AttributedQuote[]) => void
  onFacts: (facts: FactInconsistency[]) => void
  onRecheckReady: (action: (() => void) | null) => void
  onRecheckingChange: (rechecking: boolean) => void
  onRecheckMessage: (message: string) => void
}

function paragraphText(node: ProseMirrorNode): string {
  // '\n' for inline leaf nodes (like Shift+Enter <br>) keeps character indices 1-to-1 with ProseMirror positions.
  return node.textBetween(0, node.content.size, '\n', '\n')
}

function findNodePos(editor: Editor, target: ProseMirrorNode): number {
  let foundPos = -1
  editor.state.doc.forEach((node, offset) => {
    if (foundPos === -1 && node === target) foundPos = offset
  })
  return foundPos
}

function EditorPanel(props: Props): React.JSX.Element {
  const onRecheckReady = props.onRecheckReady
  const pauseTimer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const checkedNodes = useRef(new WeakSet<ProseMirrorNode>())
  const checkingNodes = useRef(new WeakSet<ProseMirrorNode>())
  const recheckingRef = useRef(false)

  function applyDialogue(
    editor: Editor,
    targetNode: ProseMirrorNode,
    paragraph: string,
    quotes: AttributedQuote[]
  ): void {
    const paragraphPos = findNodePos(editor, targetNode)
    if (paragraphPos === -1) return

    // Find each quote in the paragraph, searching after the previous one in case the same
    // words are quoted twice. +1 skips the paragraph's opening position.
    const highlighted: HighlightedQuote[] = []
    let searchFrom = 0
    for (const quote of quotes) {
      const offset = paragraph.indexOf(quote.text, searchFrom)
      if (offset === -1) continue
      highlighted.push({
        from: paragraphPos + 1 + offset,
        to: paragraphPos + 1 + offset + quote.text.length,
        speaker: quote.speaker,
        score: quote.score
      })
      searchFrom = offset + quote.text.length
    }
    const update: HighlightUpdate = {
      from: paragraphPos,
      to: paragraphPos + targetNode.nodeSize,
      quotes: highlighted
    }
    editor.view.dispatch(editor.state.tr.setMeta(dialogueHighlightKey, update))
  }

  function applyFacts(
    editor: Editor,
    targetNode: ProseMirrorNode,
    paragraph: string,
    facts: FactInconsistency[]
  ): void {
    const paragraphPos = findNodePos(editor, targetNode)
    if (paragraphPos === -1) return

    const highlighted: HighlightedFact[] = []
    for (const fact of facts) {
      if (fact.start < 0 || fact.start >= fact.end || fact.end > paragraph.length) continue
      highlighted.push({
        from: paragraphPos + 1 + fact.start,
        to: paragraphPos + 1 + fact.end,
        entity: fact.entity,
        claim: fact.claim,
        evidence: fact.evidence,
        source_title: fact.source_title,
        location: fact.location,
        score: fact.score
      })
    }
    const update: FactHighlightUpdate = {
      from: paragraphPos,
      to: paragraphPos + targetNode.nodeSize,
      facts: highlighted
    }
    editor.view.dispatch(editor.state.tr.setMeta(factHighlightKey, update))
  }

  async function checkDialogue(
    editor: Editor,
    targetNode: ProseMirrorNode,
    paragraph: string,
    paragraphs: string[]
  ): Promise<boolean> {
    const quotes = await window.api.attributeDialogue(paragraphs)
    // null = skipped because a book is being processed; keep the existing highlights.
    if (!quotes) return false
    applyDialogue(editor, targetNode, paragraph, quotes)
    return true
  }

  async function checkFacts(
    editor: Editor,
    targetNode: ProseMirrorNode,
    paragraph: string,
    paragraphs: string[]
  ): Promise<boolean> {
    const facts = await window.api.checkFacts(paragraphs)
    if (!facts) return false
    applyFacts(editor, targetNode, paragraph, facts)
    return true
  }

  async function checkDirtyParagraphs(editor: Editor): Promise<void> {
    if (recheckingRef.current) return
    const doc = editor.state.doc
    const pending: { index: number; node: ProseMirrorNode; text: string }[] = []
    doc.forEach((node, _offset, index) => {
      const text = paragraphText(node)
      if (!text.trim()) return
      if (checkedNodes.current.has(node) || checkingNodes.current.has(node)) return
      pending.push({ index, node, text })
    })

    for (const item of pending) {
      if (findNodePos(editor, item.node) === -1) continue
      checkingNodes.current.add(item.node)
      try {
        const currentDoc = editor.state.doc
        const currentIndex = findNodePos(editor, item.node)
        if (currentIndex === -1) continue

        let childIndex = -1
        currentDoc.forEach((node, _offset, idx) => {
          if (node === item.node) childIndex = idx
        })
        if (childIndex === -1) continue

        const paragraphs: string[] = []
        for (let i = Math.max(0, childIndex - contextParagraphs); i <= childIndex; i++) {
          const text = paragraphText(currentDoc.child(i))
          if (text.trim()) paragraphs.push(text)
        }

        const tasks: Promise<boolean>[] = [checkFacts(editor, item.node, item.text, paragraphs)]
        if (hasCompleteQuote(item.text)) {
          tasks.push(checkDialogue(editor, item.node, item.text, paragraphs))
        }
        const results = await Promise.all(tasks)
        if (results.every(Boolean)) {
          checkedNodes.current.add(item.node)
        }
      } finally {
        checkingNodes.current.delete(item.node)
      }
    }
  }

  async function recheckAll(editor: Editor): Promise<void> {
    if (recheckingRef.current) return
    clearTimeout(pauseTimer.current)
    recheckingRef.current = true
    props.onRecheckingChange(true)
    props.onRecheckMessage('')
    const snapshot = editor.state.doc
    const items: { node: ProseMirrorNode; text: string }[] = []
    snapshot.forEach((node) => {
      const text = paragraphText(node)
      if (text.trim()) items.push({ node, text })
    })

    try {
      if (!items.length) return
      const results = await window.api.recheckAll(items.map((item) => item.text))
      if (!results) {
        props.onRecheckMessage('Recheck skipped while a book is being processed.')
        return
      }
      if (results.length !== items.length) {
        throw new Error('Backend returned an incomplete recheck result.')
      }
      if (editor.state.doc !== snapshot) {
        props.onRecheckMessage(
          'Text changed during recheck. Run it again to check the latest text.'
        )
        return
      }

      results.forEach((result, index) => {
        const item = items[index]
        if (!item || findNodePos(editor, item.node) === -1) return
        applyDialogue(editor, item.node, item.text, result.dialogue)
        applyFacts(editor, item.node, item.text, result.facts)
        checkedNodes.current.add(item.node)
      })
    } catch (error) {
      console.error('Unable to recheck all text:', error)
      props.onRecheckMessage('Unable to recheck all text. See the console for details.')
    } finally {
      recheckingRef.current = false
      props.onRecheckingChange(false)
      if (editor.state.doc !== snapshot) {
        pauseTimer.current = setTimeout(() => void checkDirtyParagraphs(editor), typingPauseMs)
      }
    }
  }
  const recheckAllRef = useRef(recheckAll)

  // useEditor creates the editor once and keeps it between redraws.
  // "extensions" = the features the editor supports.
  const editor = useEditor({
    editable: props.modelsReady,
    extensions: [
      // Bold, italic, headings, lists, links, undo/redo, etc.
      // openOnClick: false -> clicking a link places the cursor instead of opening it.
      StarterKit.configure({ link: { openOnClick: false } }),
      TextAlign.configure({ types: ['heading', 'paragraph'] }),
      Highlight,
      DialogueHighlight,
      FactHighlight
    ],
    // Runs on every change: restart the pause timer, cancelling any pending check.
    onUpdate: ({ editor }) => {
      clearTimeout(pauseTimer.current)
      pauseTimer.current = setTimeout(() => void checkDirtyParagraphs(editor), typingPauseMs)
    },
    // Send the panel the current highlights whenever the text or the highlights change.
    onTransaction: ({ editor, transaction }) => {
      if (transaction.docChanged || transaction.getMeta(dialogueHighlightKey)) {
        props.onDialogue(listHighlights(editor.state))
      }
      if (transaction.docChanged || transaction.getMeta(factHighlightKey)) {
        props.onFacts(listFactHighlights(editor.state))
      }
    }
  })

  useEffect(() => {
    editor?.setEditable(props.modelsReady)
  }, [editor, props.modelsReady])

  useEffect(() => {
    recheckAllRef.current = recheckAll
  })

  useEffect(() => {
    if (!editor) return
    onRecheckReady(() => void recheckAllRef.current(editor))
    return () => onRecheckReady(null)
  }, [editor, onRecheckReady])

  return (
    <div className="panel editor-panel">
      <EditorToolbar editor={editor} disabled={!props.modelsReady} />
      {!props.modelsReady && (
        <div className="model-status editor-model-status">
          <LoaderCircle size={14} className="model-status-icon" />
          Loading models… Writing will be enabled when they are ready.
        </div>
      )}
      {/* EditorContent draws the editable text area. */}
      <EditorContent editor={editor} className="editor-body" />
    </div>
  )
}

export default EditorPanel
