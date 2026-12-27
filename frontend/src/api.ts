import { readEvents } from './sse'
import type { Assistant, Cart, ChatEvent, Options, Order, Profile } from './types'

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

interface ErrorBody {
  error?: { message: string }
  detail?: { loc: (string | number)[]; msg: string }[]
}

async function failure(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as ErrorBody
  const field = Array.isArray(body.detail) ? body.detail[0] : undefined
  const message =
    body.error?.message ??
    (field ? `${String(field.loc.at(-1)).replaceAll('_', ' ')}: ${field.msg}` : 'Something went wrong. Please try again.')
  return new ApiError(message, response.status)
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) throw await failure(response)
  return response
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await (await send(method, path, body)).json()) as T
}

export type ProfileFields = Omit<Profile, 'user_id' | 'email'>

export const api = {
  options: () => json<Options>('GET', '/options'),
  me: () => json<Profile>('GET', '/me'),
  signup: (body: ProfileFields & { email: string; password: string }) => json<Profile>('POST', '/auth/signup', body),
  login: (email: string, password: string) => json<Profile>('POST', '/auth/login', { email, password }),
  logout: () => send('POST', '/auth/logout'),
  updateProfile: (body: ProfileFields) => json<Profile>('PATCH', '/me', body),
  createMcpToken: () => json<{ token: string }>('POST', '/me/mcp-token'),
  assistant: () => json<Assistant | null>('GET', '/me/assistant'),
  cart: () => json<Cart>('GET', '/cart'),
  setQuantity: (dishId: string, quantity: number) =>
    json<Cart>('POST', '/cart/items', { dish_id: dishId, quantity, mode: 'set' }),
  addDish: (dishId: string, replaceCart: boolean, avoidAllergens: string[]) =>
    json<Cart>('POST', '/cart/items', {
      dish_id: dishId,
      replace_cart: replaceCart,
      avoid_allergens: avoidAllergens,
    }),
  orders: () => json<Order[]>('GET', '/orders'),
  cancelOrder: (orderId: string) => json<Order>('POST', `/orders/${orderId}/cancel`),
}

export async function* streamChat(
  message: string,
  conversationId: string | null,
  confirmationId: string | null,
): AsyncGenerator<ChatEvent> {
  const response = await send('POST', '/chat', {
    message,
    conversation_id: conversationId,
    confirmation_id: confirmationId,
  })
  if (response.body) yield* readEvents<ChatEvent>(response.body)
}
