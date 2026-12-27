import { allergenLabel } from '../labels'
import type { Cart, DishCard, DishChoices } from '../types'

interface Props {
  choices: DishChoices
  cart: Cart | null
  busy: boolean
  onAdd: (dish: DishCard, replaceCart: boolean) => void
}

export function DishCards({ choices, cart, busy, onAdd }: Props) {
  const inCart = new Set(cart?.items.map((item) => item.dish_id))
  const cartPlace = cart?.items.length ? cart.restaurant : null
  return (
    <section className="dishes" aria-label="Dishes found">
      <p className="muted">
        {choices.exact ? 'Matches that suit you' : 'Not what you asked for, but these suit you'}
      </p>
      <ul>
        {choices.dishes.map((dish) => {
          const added = inCart.has(dish.dish_id)
          // One order covers one restaurant, so a dish from elsewhere has to start a new cart.
          const replaces = cartPlace !== null && cartPlace.restaurant_id !== dish.restaurant_id
          const action = added ? 'In cart' : replaces ? 'Switch to this' : 'Add'
          return (
            <li key={dish.dish_id} className="card dish">
              <p className="dish-name">
                <span className="veg-mark" data-veg={dish.veg_type} role="img" aria-label={dish.veg_type} />
                <strong>{dish.name}</strong>
                <strong>₹{dish.price}</strong>
              </p>
              <p className="muted">{dish.restaurant_name}</p>
              <p className="dish-facts">
                <span>★ {dish.rating}</span>
                <span>Spice {dish.spice_level}/5</span>
                <span>{dish.eta_minutes} min</span>
              </p>
              <p className="muted">
                {dish.allergens.length > 0
                  ? `Contains ${dish.allergens.map(allergenLabel).join(', ')}`
                  : 'No labelled allergens'}
              </p>
              <button
                type="button"
                disabled={busy || added}
                aria-label={added ? `${dish.name} is in your cart` : `${action}: ${dish.name}, ${dish.restaurant_name}`}
                title={replaces && !added ? `Empties your ${cartPlace.name} cart first` : undefined}
                onClick={() => onAdd(dish, replaces)}
              >
                {action}
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
