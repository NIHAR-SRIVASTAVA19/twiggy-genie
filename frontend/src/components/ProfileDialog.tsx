import { useState, type FormEvent } from 'react'
import { api, ApiError, type ProfileFields } from '../api'
import type { Options, Profile } from '../types'
import { Dialog } from './Dialog'
import { ProfileFieldset } from './ProfileFieldset'

interface Props {
  profile: Profile
  options: Options
  onSaved: (profile: Profile) => void
  onClose: () => void
}

export function ProfileDialog({ profile, options, onSaved, onClose }: Props) {
  const { user_id: _id, email: _email, ...initial } = profile
  const [fields, setFields] = useState<ProfileFields>(initial)
  const [error, setError] = useState<string | null>(null)

  const save = async (event: FormEvent) => {
    event.preventDefault()
    try {
      onSaved(await api.updateProfile(fields))
      onClose()
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not save your profile.')
    }
  }

  return (
    <Dialog title="Your profile" onClose={onClose}>
      <form className="form" onSubmit={(e) => void save(e)}>
        <ProfileFieldset value={fields} options={options} onChange={setFields} />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button className="primary">Save</button>
      </form>
    </Dialog>
  )
}
