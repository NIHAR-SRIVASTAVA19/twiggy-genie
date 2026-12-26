import type { Preview } from '../types'

interface Props {
  preview: Preview
  live: boolean
  busy: boolean
  onConfirm: () => void
}

export function PreviewCard({ preview, live, busy, onConfirm }: Props) {
  const { cart } = preview
  return (
    <section className="preview" aria-label="Order preview" data-live={live}>
      <header>
        <strong>{cart.restaurant?.name}</strong>
        <span>about {cart.eta_minutes} min</span>
      </header>
      <ul>
        {cart.items.map((item) => (
          <li key={item.dish_id}>
            <span>
              {item.quantity} × {item.name}
            </span>
            <span>₹{item.line_total}</span>
          </li>
        ))}
      </ul>
      <p className="preview-total">
        <span>Total</span>
        <span>₹{cart.total}</span>
      </p>
      <p className="muted">To {preview.delivery_address}</p>
      {preview.second_confirmation_reasons.map((reason) => (
        <p key={reason} className="warning">
          {reason}. We will ask you twice.
        </p>
      ))}
      {live ? (
        <button type="button" className="primary" disabled={busy} onClick={onConfirm}>
          Yes, place it
        </button>
      ) : (
        <p className="muted">This preview is no longer active.</p>
      )}
    </section>
  )
}
