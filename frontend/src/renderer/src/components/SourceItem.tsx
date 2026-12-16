// One line in the Sources panel: an icon, the source's title, and a small remove button.
// The icon is a spinner while processing, then a globe / book / text file icon once it's done.
import { BookOpen, FileText, Globe, LoaderCircle, Trash2 } from 'lucide-react'

function SourceItem(props: {
  source: Source
  onClick: () => void
  onDelete: () => void
}): React.JSX.Element {
  const { source } = props
  const processing = source.status === 'processing'
  const Icon = processing
    ? LoaderCircle
    : source.kind === 'epub'
      ? BookOpen
      : source.kind === 'text'
        ? FileText
        : Globe

  return (
    <div className={'source-item' + (processing ? ' processing' : '')}>
      <button
        type="button"
        className="source-open"
        title={processing ? 'Processing… ' + source.ref : source.ref}
        onClick={props.onClick}
      >
        <Icon size={13} className="source-icon" />
        <span>{source.title}</span>
      </button>
      <button
        type="button"
        className="source-delete"
        title={'Remove ' + source.title}
        aria-label={'Remove ' + source.title}
        onClick={props.onDelete}
      >
        <Trash2 size={12} />
      </button>
    </div>
  )
}

export default SourceItem
