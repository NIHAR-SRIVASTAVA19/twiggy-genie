import type { ToolStep } from '../types'

const LABELS: Record<string, string> = {
  search_restaurants: 'Searched dishes',
  get_menu: 'Read the menu',
  add_to_cart: 'Updated the cart',
  view_cart: 'Checked the cart',
  preview_order: 'Previewed the order',
  place_order: 'Placed the order',
  track_order: 'Checked the order',
  cancel_order: 'Cancelled the order',
}

export function ToolTrace({ steps }: { steps: ToolStep[] }) {
  if (steps.length === 0) return null
  return (
    <ol className="trace" aria-label="What Genie did">
      {steps.map((step) => (
        <li key={step.id} data-status={step.status}>
          <details>
            <summary>
              <span className="trace-label">
                {step.status === 'refused' ? `Refused by Twiggy: ${step.name}` : (LABELS[step.name] ?? step.name)}
              </span>
              <span className="trace-summary">{step.status === 'running' ? 'working…' : step.summary}</span>
            </summary>
            <pre>
              {step.name}({JSON.stringify(step.arguments, null, 2)})
              {step.ms !== undefined && `\n${step.ms} ms`}
            </pre>
          </details>
        </li>
      ))}
    </ol>
  )
}
