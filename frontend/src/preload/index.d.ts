import { ElectronAPI } from '@electron-toolkit/preload'
import type {
  api,
  AttributedQuote as PreloadAttributedQuote,
  Character as PreloadCharacter,
  FactInconsistency as PreloadFactInconsistency,
  ParagraphCheck as PreloadParagraphCheck,
  Source as PreloadSource
} from './index'

declare global {
  type Source = PreloadSource
  type Character = PreloadCharacter
  type AttributedQuote = PreloadAttributedQuote
  type FactInconsistency = PreloadFactInconsistency
  type ParagraphCheck = PreloadParagraphCheck

  interface Window {
    electron: ElectronAPI
    api: typeof api
  }
}
