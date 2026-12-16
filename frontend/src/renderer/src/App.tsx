// The whole page: custom title bar on top, three panels side by side below it.
import { useCallback, useEffect, useRef, useState } from 'react'
import TitleBar from './components/TitleBar'
import SourcesPanel from './components/SourcesPanel'
import EditorPanel from './components/EditorPanel'
import FeedbackPanel from './components/FeedbackPanel'

function App(): React.JSX.Element {
  // Every highlighted (checked) quote and factual inconsistency in the document.
  const [dialogue, setDialogue] = useState<AttributedQuote[]>([])
  const [facts, setFacts] = useState<FactInconsistency[]>([])
  const [modelsReady, setModelsReady] = useState(false)
  const [rechecking, setRechecking] = useState(false)
  const [recheckMessage, setRecheckMessage] = useState('')
  const recheckAction = useRef<(() => void) | null>(null)
  const registerRecheckAction = useCallback((action: (() => void) | null) => {
    recheckAction.current = action
  }, [])

  useEffect(() => {
    let active = true
    let retryTimer: ReturnType<typeof setTimeout> | undefined

    async function checkModelReadiness(): Promise<void> {
      try {
        const ready = await window.api.modelReady()
        if (!active) return
        setModelsReady(ready)
        if (!ready) retryTimer = setTimeout(() => void checkModelReadiness(), 500)
      } catch (error) {
        if (!active) return
        console.error('Unable to check backend model readiness:', error)
        retryTimer = setTimeout(() => void checkModelReadiness(), 2000)
      }
    }

    void checkModelReadiness()
    return () => {
      active = false
      if (retryTimer) clearTimeout(retryTimer)
    }
  }, [])

  return (
    <div className="app">
      <TitleBar />
      <div className="panels">
        <SourcesPanel />
        <EditorPanel
          modelsReady={modelsReady}
          onDialogue={setDialogue}
          onFacts={setFacts}
          onRecheckReady={registerRecheckAction}
          onRecheckingChange={setRechecking}
          onRecheckMessage={setRecheckMessage}
        />
        <FeedbackPanel
          modelsReady={modelsReady}
          dialogue={dialogue}
          facts={facts}
          rechecking={rechecking}
          recheckDisabled={!modelsReady}
          recheckMessage={recheckMessage}
          onRecheck={() => recheckAction.current?.()}
        />
      </div>
    </div>
  )
}

export default App
