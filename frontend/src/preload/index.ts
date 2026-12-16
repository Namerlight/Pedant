import { contextBridge, ipcRenderer } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'

// One added webpage or file, as returned by the backend's /sources routes.
// "processing" while it is being parsed / labelled / embedded, then "done".
export type Source = {
  id: string
  kind: 'webpage' | 'epub' | 'text'
  ref: string
  title: string
  status: 'processing' | 'done'
}

// A book character with a random sample of their dialogue (see backend ingest.list_characters).
export type Character = { name: string; line_count: number; lines: string[] }

// A quote from the paragraph being written, with ModernBookNLP's speaker (null if unknown)
// and how well it matches that speaker's style (0-1; a placeholder for now, null if no speaker).
export type AttributedQuote = { text: string; speaker: string | null; score: number | null }

// A prose description in the active paragraph that contradicts an ingested canonical source.
export type FactInconsistency = {
  text: string
  start: number
  end: number
  entity: string
  claim: string
  evidence: string
  source_title: string
  location: string
  score: number
}

export type ParagraphCheck = {
  dialogue: AttributedQuote[]
  facts: FactInconsistency[]
}

// Custom APIs for renderer. Each call is handled in src/main/index.ts, which talks to the backend.
export const api = {
  // Whether the backend's speaker and fact-check models have finished loading.
  modelReady: (): Promise<boolean> =>
    ipcRenderer
      .invoke('backend:health')
      .then((health) => Boolean(health.model_ready && (health.facts_ready ?? true))),
  listSources: (): Promise<Source[]> => ipcRenderer.invoke('sources:list'),
  deleteSource: (sourceId: string): Promise<void> =>
    ipcRenderer.invoke('sources:delete', sourceId).then(() => undefined),
  addWebpage: (url: string): Promise<Source> => ipcRenderer.invoke('sources:add-webpage', url),
  // Opens the system file picker; resolves to null if the user cancels.
  addEpub: (): Promise<Source | null> => ipcRenderer.invoke('sources:add-epub'),
  addTextFile: (): Promise<Source | null> => ipcRenderer.invoke('sources:add-text'),
  listCharacters: (sourceId: string): Promise<Character[]> =>
    ipcRenderer.invoke('sources:characters', sourceId),
  // The last paragraph is the one being checked; earlier ones are context.
  // Resolves to null when skipped because a book is being processed.
  attributeDialogue: (paragraphs: string[]): Promise<AttributedQuote[] | null> =>
    ipcRenderer.invoke('dialogue:attribute', paragraphs),
  checkFacts: (paragraphs: string[]): Promise<FactInconsistency[] | null> =>
    ipcRenderer.invoke('facts:check', paragraphs),
  recheckAll: (paragraphs: string[]): Promise<ParagraphCheck[] | null> =>
    ipcRenderer.invoke('checks:all', paragraphs)
}

// Use `contextBridge` APIs to expose Electron APIs to
// renderer only if context isolation is enabled, otherwise
// just add to the DOM global.
if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld('electron', electronAPI)
    contextBridge.exposeInMainWorld('api', api)
  } catch (error) {
    console.error(error)
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI
  // @ts-ignore (define in dts)
  window.api = api
}
