import { useEffect, useState } from 'react'
import { api } from './api'
import type { Assistant } from './types'

const POLL_MS = 15_000
const ACTIVE_SECONDS = 120

export const isActive = (assistant: Assistant) => assistant.seconds_ago < ACTIVE_SECONDS

/** Assistants call Twiggy only when they need it, so "connected" always comes with when it was last used. */
export function lastUsed(assistant: Assistant): string {
  if (isActive(assistant)) return 'active now'
  const minutes = Math.floor(assistant.seconds_ago / 60)
  if (minutes < 60) return `used ${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  return hours < 24 ? `used ${hours} h ago` : `used ${Math.floor(hours / 24)} d ago`
}

/** The outside assistant using this account, checked regularly while the page is on screen. */
export function useAssistant(): Assistant | null {
  const [assistant, setAssistant] = useState<Assistant | null>(null)
  useEffect(() => {
    const check = () => {
      // A missed check is harmless: the next one follows shortly.
      if (!document.hidden) api.assistant().then(setAssistant, () => undefined)
    }
    check()
    const timer = setInterval(check, POLL_MS)
    document.addEventListener('visibilitychange', check)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', check)
    }
  }, [])
  return assistant
}
