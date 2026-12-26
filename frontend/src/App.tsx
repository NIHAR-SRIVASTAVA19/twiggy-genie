import { useEffect, useState } from 'react'
import { api, ApiError } from './api'
import { AuthScreen } from './components/AuthScreen'
import { Workspace } from './components/Workspace'
import type { Options, Profile } from './types'

export function App() {
  const [options, setOptions] = useState<Options | null>(null)
  // undefined while we find out, null when logged out
  const [profile, setProfile] = useState<Profile | null | undefined>(undefined)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    api.options().then(setOptions, () => setFailed(true))
    api.me().then(setProfile, (cause: unknown) => {
      if (cause instanceof ApiError && cause.status === 401) setProfile(null)
      else setFailed(true)
    })
  }, [])

  if (failed) return <p className="splash">Twiggy is not reachable right now. Please refresh in a moment.</p>
  if (!options || profile === undefined) return <p className="splash">Loading Twiggy…</p>
  if (!profile) return <AuthScreen options={options} onLogin={setProfile} />
  return (
    <Workspace
      key={profile.user_id}
      profile={profile}
      options={options}
      onProfileChange={setProfile}
      onLogout={() => {
        void api.logout().finally(() => setProfile(null))
      }}
    />
  )
}
