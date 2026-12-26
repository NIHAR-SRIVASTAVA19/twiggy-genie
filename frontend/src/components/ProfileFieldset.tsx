import type { ProfileFields } from '../api'
import { allergenLabel, DIET_LABELS } from '../labels'
import type { Options } from '../types'

interface Props {
  value: ProfileFields
  options: Options
  onChange: (value: ProfileFields) => void
}

export function ProfileFieldset({ value, options, onChange }: Props) {
  const set = (change: Partial<ProfileFields>) => onChange({ ...value, ...change })
  const toggle = (allergen: string) =>
    set({
      allergens: value.allergens.includes(allergen)
        ? value.allergens.filter((a) => a !== allergen)
        : [...value.allergens, allergen],
    })

  return (
    <>
      <label>
        Name
        <input required maxLength={80} value={value.name} autoComplete="name" onChange={(e) => set({ name: e.target.value })} />
      </label>
      <div className="row">
        <label>
          City
          <select
            value={value.city}
            onChange={(e) => set({ city: e.target.value, locality: options.cities[e.target.value][0] })}
          >
            {Object.keys(options.cities).map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label>
          Locality
          <select value={value.locality} onChange={(e) => set({ locality: e.target.value })}>
            {options.cities[value.city].map((locality) => (
              <option key={locality}>{locality}</option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Flat, building and street
        <input
          required
          minLength={3}
          maxLength={200}
          value={value.address_line}
          autoComplete="street-address"
          onChange={(e) => set({ address_line: e.target.value })}
        />
      </label>
      <div className="row">
        <label>
          Diet
          <select value={value.diet} onChange={(e) => set({ diet: e.target.value })}>
            {options.diets.map((diet) => (
              <option key={diet} value={diet}>
                {DIET_LABELS[diet] ?? diet}
              </option>
            ))}
          </select>
        </label>
        <label>
          Budget per order (₹)
          <input
            type="number"
            min={1}
            max={100000}
            placeholder="No limit"
            value={value.budget ?? ''}
            onChange={(e) => set({ budget: e.target.value ? Number(e.target.value) : null })}
          />
        </label>
      </div>
      <fieldset>
        <legend>Allergies. Genie will never add these.</legend>
        <div className="chips">
          {options.allergens.map((allergen) => (
            <label key={allergen} className="chip-toggle">
              <input type="checkbox" checked={value.allergens.includes(allergen)} onChange={() => toggle(allergen)} />
              <span>{allergenLabel(allergen)}</span>
            </label>
          ))}
        </div>
      </fieldset>
    </>
  )
}
