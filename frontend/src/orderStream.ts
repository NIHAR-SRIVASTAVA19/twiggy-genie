import type { Order, OrderStatus } from './types'

export const FINAL: OrderStatus[] = ['DELIVERED', 'CANCELLED']

/** The server pings every 2 seconds, so a longer silence means the connection has stalled without closing. */
export const SILENCE_MS = 10_000

/** Follow an order until it is finished, reconnecting whenever the stream goes quiet. Returns a stop function. */
export function followOrder(orderId: string, onChange: (order: Order) => void): () => void {
  let source: EventSource
  let watchdog: ReturnType<typeof setTimeout>

  const stop = () => {
    clearTimeout(watchdog)
    source.close()
  }
  const heard = () => {
    clearTimeout(watchdog)
    watchdog = setTimeout(() => {
      source.close()
      connect()
    }, SILENCE_MS)
  }
  const connect = () => {
    source = new EventSource(`/api/orders/${orderId}/events`)
    source.addEventListener('ping', heard)
    source.onmessage = (event: MessageEvent<string>) => {
      heard()
      const order = JSON.parse(event.data) as Order
      if (FINAL.includes(order.status)) stop()
      onChange(order)
    }
    heard()
  }

  connect()
  return stop
}
