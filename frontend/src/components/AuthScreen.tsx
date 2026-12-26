import { useState, type FormEvent } from 'react'
import { api, ApiError, type ProfileFields } from '../api'
import type { Options, Profile } from '../types'
import { Brand } from './Brand'
import { ProfileFieldset } from './ProfileFieldset'

interface Props {
  options: Options
  onLogin: (profile: Profile) => void
}

export function AuthScreen({ options, onLogin }: Props) {
  const firstCity = Object.keys(options.cities)[0]
  const [mode, setMode] = useState<'signup' | 'login'>('signup')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fields, setFields] = useState<ProfileFields>({
    name: '',
    city: firstCity,
    locality: options.cities[firstCity][0],
    address_line: '',
    diet: 'veg',
    allergens: [],
    budget: 500,
  })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onLogin(await (mode === 'signup' ? api.signup({ ...fields, email, password }) : api.login(email, password)))
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not reach Twiggy. Please try again.')
      setBusy(false)
    }
  }

  return (
    <main className="auth">
      <section className="auth-pitch">
        <Brand />
        <h1>Say what you feel like eating.</h1>
        <p>
          “Something spicy under ₹300 in 30 minutes, no peanuts.” Genie finds it, checks it against your diet and
          allergies, and orders only after you say yes.
        </p>
        <p className="muted">Works here, and from Claude, Cursor or any assistant that speaks MCP.</p>
      </section>
      <form className="card form" onSubmit={(e) => void submit(e)}>
        <div className="tabs">
          <button type="button" aria-pressed={mode === 'signup'} onClick={() => setMode('signup')}>
            Sign up
          </button>
          <button type="button" aria-pressed={mode === 'login'} onClick={() => setMode('login')}>
            Log in
          </button>
        </div>
        {mode === 'signup' && <ProfileFieldset value={fields} options={options} onChange={setFields} />}
        <div className="row">
          <label>
            Email
            <input type="email" required value={email} autoComplete="email" onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Password
            <input
              type="password"
              required
              minLength={mode === 'signup' ? 8 : undefined}
              value={password}
              autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy}>
          {mode === 'signup' ? 'Create account' : 'Log in'}
        </button>
      </form>
    </main>
  )
}
