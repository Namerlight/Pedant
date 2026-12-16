// Right panel: a heading plus a stack of FeedbackCards.
import { LoaderCircle, RefreshCw } from 'lucide-react'
import FeedbackCard from './FeedbackCard'
import PanelHeader from './PanelHeader'

type Props = {
  modelsReady: boolean
  dialogue: AttributedQuote[] // every highlighted quote in the document, in order
  facts: FactInconsistency[] // every highlighted entity contradiction in the document, in order
  rechecking: boolean
  recheckDisabled: boolean
  recheckMessage: string
  onRecheck: () => void
}

function FeedbackPanel(props: Props): React.JSX.Element {
  return (
    <div className="panel feedback-panel">
      <PanelHeader
        title="Feedback"
        count={props.dialogue.length + props.facts.length}
        action={
          <button
            className="feedback-recheck-button"
            title={props.rechecking ? 'Rechecking all text' : 'Recheck all text'}
            disabled={props.recheckDisabled || props.rechecking}
            onClick={props.onRecheck}
          >
            {props.rechecking ? (
              <LoaderCircle size={16} className="model-status-icon" />
            ) : (
              <RefreshCw size={16} />
            )}
            {props.rechecking ? 'Rechecking…' : 'Recheck all text'}
          </button>
        }
      />
      <div className="panel-body">
        {!props.modelsReady && (
          <div className="model-status">
            <LoaderCircle size={14} className="model-status-icon" />
            Loading models…
          </div>
        )}
        {props.rechecking && (
          <div className="model-status">
            <LoaderCircle size={14} className="model-status-icon" />
            Rechecking all text…
          </div>
        )}
        {!props.rechecking && props.recheckMessage && (
          <div className="model-status">{props.recheckMessage}</div>
        )}
        {props.facts.map((fact, i) => (
          <FeedbackCard
            key={`fact-${i}`}
            color="var(--card-factcheck)"
            message={fact.text}
            detail={fact.evidence}
            linkLabel={`${fact.entity} · ${fact.source_title} (${fact.location})`}
            score={fact.score}
          />
        ))}
        {/* "i" (the index) is used as the key since highlights have no ids. */}
        {props.dialogue.map((quote, i) => (
          <FeedbackCard
            key={`quote-${i}`}
            color="var(--card-canon)"
            message={quote.text}
            linkLabel={quote.speaker ?? 'Unknown speaker'}
            score={quote.score}
          />
        ))}
      </div>
    </div>
  )
}

export default FeedbackPanel
