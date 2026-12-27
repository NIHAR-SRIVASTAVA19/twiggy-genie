import type { Cart, Order, OrderStatus } from '../types'

const STAGES: [OrderStatus, string][] = [
  ['PLACED', 'Placed'],
  ['ACCEPTED', 'Accepted'],
  ['PREPARING', 'Preparing'],
  ['OUT_FOR_DELIVERY', 'On the way'],
  ['DELIVERED', 'Delivered'],
]

function OrderTracker({ order, onCancel }: { order: Order; onCancel: () => void }) {
  const reached = STAGES.findIndex(([status]) => status === order.status)
  return (
    <section className="card panel" aria-label="Current order">
      <h2>Your order</h2>
      <p>
        <strong>{order.restaurant_name}</strong> · ₹{order.total}
      </p>
      {order.status === 'CANCELLED' ? (
        <p className="warning">Cancelled</p>
      ) : (
        <ol className="stages">
          {STAGES.map(([status, label], index) => (
            <li key={status} data-done={index <= reached} aria-current={index === reached ? 'step' : undefined}>
              {label}
            </li>
          ))}
        </ol>
      )}
      <p className="muted">Demo speed: the whole delivery is simulated in about 2 minutes.</p>
      {order.can_cancel && (
        <button type="button" onClick={onCancel}>
          Cancel order
        </button>
      )}
    </section>
  )
}

interface Props {
  cart: Cart | null
  order: Order | null
  busy: boolean
  onQuantity: (dishId: string, quantity: number) => void
  onReview: () => void
  onCancelOrder: (orderId: string) => void
}

export function SidePanel({ cart, order, busy, onQuantity, onReview, onCancelOrder }: Props) {
  return (
    <aside className="side">
      {order && <OrderTracker order={order} onCancel={() => onCancelOrder(order.order_id)} />}
      <section className="card panel" aria-label="Your cart">
        <h2>Your cart</h2>
        {cart && cart.items.length > 0 ? (
          <>
            <p className="muted">
              {cart.restaurant?.name} · about {cart.eta_minutes} min
            </p>
            <ul className="lines">
              {cart.items.map((item) => (
                <li key={item.dish_id}>
                  <span className="veg-mark" data-veg={item.veg_type} role="img" aria-label={item.veg_type} />
                  <span className="line-name">{item.name}</span>
                  <span>₹{item.line_total}</span>
                  <span className="stepper">
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`One less ${item.name}`}
                      onClick={() => onQuantity(item.dish_id, item.quantity - 1)}
                    >
                      −
                    </button>
                    <span aria-label="Quantity">{item.quantity}</span>
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`One more ${item.name}`}
                      onClick={() => onQuantity(item.dish_id, item.quantity + 1)}
                    >
                      +
                    </button>
                  </span>
                </li>
              ))}
            </ul>
            <p className="preview-total">
              <span>Total</span>
              <span>₹{cart.total}</span>
            </p>
            {cart.warnings.map((warning) => (
              <p key={warning} className="warning">
                {warning}
              </p>
            ))}
            <button type="button" className="primary" disabled={busy} onClick={onReview}>
              Review order
            </button>
          </>
        ) : (
          <p className="muted">Nothing here yet. Tell Genie what you would like.</p>
        )}
      </section>
    </aside>
  )
}
