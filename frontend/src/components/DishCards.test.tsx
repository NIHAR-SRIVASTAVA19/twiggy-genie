import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import type { Cart, DishCard } from '../types'
import { DishCards } from './DishCards'

const dish = (dish_id: string, restaurant_id: string): DishCard => ({
  dish_id,
  name: `Dish ${dish_id}`,
  price: 92,
  veg_type: 'veg',
  spice_level: 2,
  allergens: ['tree_nut'],
  rating: 4.9,
  eta_minutes: 28,
  restaurant_id,
  restaurant_name: `Place ${restaurant_id}`,
})
const cartWith = (dish_id: string, restaurant_id: string) =>
  ({ restaurant: { restaurant_id, name: `Place ${restaurant_id}` }, items: [{ dish_id }] }) as Cart

function render(cart: Cart | null, exact = true) {
  const choices = { exact, avoid_allergens: [], dishes: [dish('D1', 'R1'), dish('D2', 'R1'), dish('D3', 'R2')] }
  return renderToStaticMarkup(<DishCards choices={choices} cart={cart} busy={false} onAdd={() => undefined} />)
}
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>([^<]*)</g)].map((match) => match[1])

test('a card shows what is needed to choose', () => {
  const html = render(null)
  for (const fact of ['Dish D1', '₹92', 'Place R1', '★ 4.9', 'Spice 2/5', '28 min', 'Contains tree nut']) {
    expect(html.replaceAll('<!-- -->', '')).toContain(fact)
  }
  expect(buttons(html)).toEqual(['Add', 'Add', 'Add'])
})

test('buttons say when a dish is in the cart or would replace it', () => {
  const html = render(cartWith('D1', 'R1'))
  expect(buttons(html)).toEqual(['In cart', 'Add', 'Switch to this'])
  expect(html).toContain('Empties your Place R1 cart first')
})

test('alternatives are not passed off as matches', () => {
  expect(render(null, false)).toContain('Not what you asked for')
})
