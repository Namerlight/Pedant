// Small uppercase heading at the top of a side panel, e.g. "SOURCES (3)  +".
// Usage: <PanelHeader title="Sources" count={3} badgeColor="var(--accent-2)" onAdd={...} />
import { ArrowLeft, Plus } from 'lucide-react'

type Props = {
  title: string
  count?: number // number shown in a small colored badge (optional)
  badgeColor?: string // badge color; defaults to the theme's main accent
  action?: React.ReactNode // custom action displayed at the right edge
  onAdd?: () => void // called when "+" is clicked; no "+" button without it
  onBack?: () => void // called when the back arrow is clicked; no arrow without it
}

function PanelHeader(props: Props): React.JSX.Element {
  const color = props.badgeColor || 'var(--accent)'

  return (
    <div className="panel-header">
      <span className="panel-title">
        {props.onBack && (
          <button className="panel-header-button" title="Back" onClick={props.onBack}>
            <ArrowLeft size={15} />
          </button>
        )}
        <span className="panel-title-text">{props.title}</span>
        {/* "!== undefined" so a count of 0 still shows. */}
        {props.count !== undefined && (
          <span
            className="panel-badge"
            style={{
              color: color,
              backgroundColor: `color-mix(in srgb, ${color} 20%, transparent)`
            }}
          >
            {props.count}
          </span>
        )}
      </span>
      {/* "&&" = only draw the button when onAdd was given. */}
      {props.action ||
        (props.onAdd && (
          <button
            className="panel-header-button"
            title={'Add to ' + props.title}
            onClick={props.onAdd}
          >
            <Plus size={15} />
          </button>
        ))}
    </div>
  )
}

export default PanelHeader
