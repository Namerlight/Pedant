// Replaces the sources list when a book is clicked: the book's characters, each a dropdown of
// up to 20 randomly chosen lines of their dialogue. The back arrow returns to the list.
import { useEffect, useState } from 'react'
import PanelHeader from './PanelHeader'

function SourceDetails(props: { source: Source; onBack: () => void }): React.JSX.Element {
  // null = still loading.
  const [characters, setCharacters] = useState<Character[] | null>(null)

  useEffect(() => {
    window.api.listCharacters(props.source.id).then(setCharacters)
  }, [props.source.id])

  return (
    <div className="panel sources-panel">
      <PanelHeader
        title={props.source.title}
        count={characters?.length}
        badgeColor="var(--accent-2)"
        onBack={props.onBack}
      />
      <div className="panel-body">
        {characters === null && <p className="source-status">Loading characters…</p>}
        {/* <details>/<summary> is the browser's built-in dropdown: click the summary to open it. */}
        {characters?.map((character) => (
          <details key={character.name} className="character">
            <summary>
              {character.name}
              <span className="character-count">{character.line_count}</span>
            </summary>
            <ul>
              {character.lines.map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </div>
  )
}

export default SourceDetails
