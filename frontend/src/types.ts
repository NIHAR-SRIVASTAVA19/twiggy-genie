export interface Profile {
  user_id: string
  name: string
  email: string | null
  city: string
  locality: string
  address_line: string
  diet: string
  allergens: string[]
  budget: number | null
}

/** An outside assistant using this account over MCP. */
export interface Assistant {
  name: string
  seconds_ago: number
}

export interface Options {
  cities: Record<string, string[]>
  diets: string[]
  allergens: string[]
}

export interface CartLine {
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
  veg_type: string
}

export interface Cart {
  restaurant: { restaurant_id: string; name: string; travel_minutes: number } | null
  items: CartLine[]
  total: number
  eta_minutes: number | null
  avoid_allergens: string[]
  budget: number | null
  warnings: string[]
}

export interface Preview {
  confirmation_id: string
  expires_at: string
  cart: Cart
  delivery_address: string
  needs_second_confirmation: boolean
  second_confirmation_reasons: string[]
}

export type OrderStatus = 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'

export interface Order {
  order_id: string
  status: OrderStatus
  restaurant_name: string
  items: { dish_id: string; name: string; quantity: number; unit_price: number }[]
  total: number
  delivery_address: string
  eta_minutes: number
  can_cancel: boolean
}

export interface ToolStep {
  id: string
  name: string
  arguments: Record<string, unknown>
  status: 'running' | 'ok' | 'refused'
  summary?: string
  ms?: number
}

export interface DishCard {
  dish_id: string
  name: string
  price: number
  veg_type: string
  spice_level: number
  allergens: string[]
  rating: number
  eta_minutes: number
  restaurant_id: string
  restaurant_name: string
}

export interface DishChoices {
  /** False when nothing matched and these are alternatives. */
  exact: boolean
  avoid_allergens: string[]
  dishes: DishCard[]
}

export type ChatEvent =
  | { type: 'start'; conversation_id: string }
  | { type: 'token'; text: string }
  | ({ type: 'tool' } & ToolStep)
  | { type: 'cart'; cart: Cart }
  | { type: 'dishes'; choices: DishChoices }
  | { type: 'preview'; preview: Preview }
  | { type: 'order'; order: Order }
  | { type: 'usage'; input_tokens: number; output_tokens: number }
  | { type: 'done' }
  | { type: 'error'; message: string }

export type ChatItem =
  | { kind: 'user'; id: number; text: string }
  | {
      kind: 'genie'
      id: number
      text: string
      steps: ToolStep[]
      choices?: DishChoices
      preview?: Preview
      failed?: boolean
    }
  | { kind: 'update'; id: number; text: string }
