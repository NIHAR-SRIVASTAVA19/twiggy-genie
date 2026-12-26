import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, streamChat } from './api'
import type { Cart, ChatItem, Order, OrderStatus } from './types'

const FINAL: OrderStatus[] = ['DELIVERED', 'CANCELLED']

const UPDATE_TEXT: Partial<Record<OrderStatus, (order: Order) => string>> = {
  ACCEPTED: (o) => `${o.restaurant_name} accepted your order.`,
  PREPARING: (o) => `${o.restaurant_name} is preparing your food.`,
  OUT_FOR_DELIVERY: () => 'Your order is out for delivery.',
  DELIVERED: () => 'Delivered. Enjoy your meal!',
  CANCELLED: () => 'Your order was cancelled.',
}

type GenieItem = Extract<ChatItem, { kind: 'genie' }>

export function useGenie(onReply: (text: string) => void) {
  const [items, setItems] = useState<ChatItem[]>([])
  const [cart, setCart] = useState<Cart | null>(null)
  const [order, setOrder] = useState<Order | null>(null)
  const [busy, setBusy] = useState(false)
  const [liveConfirmation, setLiveConfirmation] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const nextId = useRef(0)
  const conversationId = useRef<string | null>(null)
  const tracking = useRef<{ orderId: string; source: EventSource } | null>(null)

  const track = useCallback((placed: Order) => {
    setOrder(placed)
    if (FINAL.includes(placed.status) || tracking.current?.orderId === placed.order_id) return
    tracking.current?.source.close()
    const source = new EventSource(`/api/orders/${placed.order_id}/events`)
    tracking.current = { orderId: placed.order_id, source }
    // The first message repeats the status already on screen.
    let shown: OrderStatus = placed.status
    source.onmessage = (event: MessageEvent<string>) => {
      const latest = JSON.parse(event.data) as Order
      setOrder(latest)
      const text = UPDATE_TEXT[latest.status]?.(latest)
      if (latest.status !== shown && text) {
        setItems((all) => [...all, { kind: 'update', id: nextId.current++, text }])
      }
      shown = latest.status
      if (FINAL.includes(latest.status)) source.close()
    }
  }, [])

  useEffect(() => {
    api.cart().then(setCart, () => setError('Could not load your cart.'))
    api.orders().then(
      (orders) => {
        const latest = orders[0]
        if (latest && !FINAL.includes(latest.status)) track(latest)
      },
      () => setError('Could not load your orders.'),
    )
    return () => {
      tracking.current?.source.close()
      tracking.current = null
    }
  }, [track])

  const send = useCallback(
    async (text: string, confirmationId: string | null = null) => {
      const replyId = nextId.current + 1
      nextId.current += 2
      const edit = (change: (item: GenieItem) => GenieItem) =>
        setItems((all) => all.map((item) => (item.id === replyId && item.kind === 'genie' ? change(item) : item)))

      setBusy(true)
      setError(null)
      setLiveConfirmation(null)
      setItems((all) => [
        ...all,
        { kind: 'user', id: replyId - 1, text },
        { kind: 'genie', id: replyId, text: '', steps: [] },
      ])
      let reply = ''
      try {
        for await (const event of streamChat(text, conversationId.current, confirmationId)) {
          switch (event.type) {
            case 'start':
              conversationId.current = event.conversation_id
              break
            case 'token':
              reply += event.text
              edit((item) => ({ ...item, text: item.text + event.text }))
              break
            case 'tool': {
              const { type: _, ...step } = event
              edit((item) => ({
                ...item,
                steps: item.steps.some((s) => s.id === step.id)
                  ? item.steps.map((s) => (s.id === step.id ? step : s))
                  : [...item.steps, step],
              }))
              break
            }
            case 'cart':
              setCart(event.cart)
              break
            case 'preview':
              edit((item) => ({ ...item, preview: event.preview }))
              setLiveConfirmation(event.preview.confirmation_id)
              break
            case 'order':
              track(event.order)
              api.cart().then(setCart, () => undefined)
              break
            case 'error':
              edit((item) => ({ ...item, text: event.message, failed: true }))
              setLiveConfirmation(null)
              break
          }
        }
        if (reply) onReply(reply)
      } catch (cause) {
        const message = cause instanceof ApiError ? cause.message : 'The connection dropped. Please try again.'
        edit((item) => ({ ...item, text: message, failed: true }))
      } finally {
        setBusy(false)
      }
    },
    [onReply, track],
  )

  const setQuantity = useCallback(async (dishId: string, quantity: number) => {
    // Any edit makes the preview on screen out of date; the server would refuse it anyway.
    setLiveConfirmation(null)
    setError(null)
    try {
      setCart(await api.setQuantity(dishId, quantity))
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not update the cart.')
    }
  }, [])

  const cancelOrder = useCallback(async (orderId: string) => {
    setError(null)
    try {
      setOrder(await api.cancelOrder(orderId))
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not cancel the order.')
    }
  }, [])

  return { items, cart, order, busy, liveConfirmation, error, send, setQuantity, cancelOrder }
}
