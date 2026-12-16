// Left panel: a heading plus a list of sources loaded from the backend.
// The "+" button opens a small menu to add a webpage or local file.
// Clicking a webpage opens it in the default browser; clicking a processed book swaps this panel
// for that book's details (its characters and their dialogue).
import { useEffect, useState } from 'react'
import SourceItem from './SourceItem'
import SourceDetails from './SourceDetails'
import PanelHeader from './PanelHeader'

function SourcesPanel(): React.JSX.Element {
  const [sources, setSources] = useState<Source[]>([])
  const [menuOpen, setMenuOpen] = useState(false)
  const [urlFormOpen, setUrlFormOpen] = useState(false)
  const [url, setUrl] = useState('')
  const [openBook, setOpenBook] = useState<Source | null>(null)

  // Load the saved sources once, when the panel first appears.
  useEffect(() => {
    window.api.listSources().then(setSources).catch((error) => {
      console.error('Failed to load sources', error)
    })
  }, [])

  // While any source is still processing, re-fetch the list every 2 seconds so its
  // spinner turns into a finished icon. Retry after transient request failures.
  useEffect(() => {
    if (!sources.some((s) => s.status === 'processing')) return

    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async (): Promise<void> => {
      try {
        const updatedSources = await window.api.listSources()
        if (cancelled) return
        setSources(updatedSources)
        if (updatedSources.some((s) => s.status === 'processing')) {
          timer = setTimeout(poll, 2000)
        }
      } catch (error) {
        console.error('Failed to refresh sources while processing', error)
        if (!cancelled) timer = setTimeout(poll, 2000)
      }
    }

    timer = setTimeout(poll, 2000)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [sources])

  // The backend replies straight away with the new source marked "processing".
  function add(request: Promise<Source | null>): void {
    setMenuOpen(false)
    setUrlFormOpen(false)
    request.then(() => window.api.listSources()).then(setSources)
  }

  function submitUrl(event: React.FormEvent): void {
    event.preventDefault() // stop the form from reloading the page
    add(window.api.addWebpage(url))
    setUrl('')
  }

  // window.open is routed to the default browser by setWindowOpenHandler in src/main/index.ts.
  function openSource(source: Source): void {
    if (source.kind === 'webpage') window.open(source.ref)
    else if (source.status === 'done') setOpenBook(source)
  }

  function removeSource(sourceId: string): void {
    window.api
      .deleteSource(sourceId)
      .then(() => window.api.listSources())
      .then(setSources)
      .catch((error) => console.error('Failed to delete source', error))
  }

  if (openBook) return <SourceDetails source={openBook} onBack={() => setOpenBook(null)} />

  return (
    <div className="panel sources-panel">
      <PanelHeader
        title="Sources"
        count={sources.length}
        badgeColor="var(--accent-2)"
        onAdd={() => setMenuOpen(!menuOpen)}
      />
      {menuOpen && (
        <div className="add-menu">
          <button
            onClick={() => {
              setMenuOpen(false)
              setUrlFormOpen(true)
            }}
          >
            Add webpage (URL)
          </button>
          <button onClick={() => add(window.api.addEpub())}>Add Ebook (EPUB)</button>
          <button onClick={() => add(window.api.addTextFile())}>
            Add Text File (TXT/MD)
          </button>
        </div>
      )}
      {/* panel-body is the part that scrolls; the header stays put. */}
      <div className="panel-body">
        {urlFormOpen && (
          <form className="url-form" onSubmit={submitUrl}>
            <input
              type="url"
              required
              autoFocus
              placeholder="https://..."
              value={url}
              onChange={(event) => setUrl(event.target.value)}
            />
            <button type="submit">Add</button>
            <button type="button" onClick={() => setUrlFormOpen(false)}>
              Cancel
            </button>
          </form>
        )}
        {/* .map turns each source into a <SourceItem>. React needs a unique "key" for list items. */}
        {sources.map((s) => (
          <SourceItem
            key={s.id}
            source={s}
            onClick={() => openSource(s)}
            onDelete={() => removeSource(s.id)}
          />
        ))}
      </div>
    </div>
  )
}

export default SourcesPanel
