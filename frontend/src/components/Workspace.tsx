import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../api'
import { isActive, lastUsed, useAssistant } from '../assistant'
import { allergenLabel, DIET_LABELS } from '../labels'
import { suggestionsFor } from '../suggestions'
import type { ChatItem, Options, Profile } from '../types'
import { useGenie } from '../useGenie'
import { useVoice, voiceSupported } from '../useVoice'
import { Brand } from './Brand'
import { ConnectDialog } from './ConnectDialog'
import { DishCards } from './DishCards'
import { PreviewCard } from './PreviewCard'
import { ProfileDialog } from './ProfileDialog'
import { SidePanel } from './SidePanel'
import { ToolTrace } from './ToolTrace'

interface Props {
  profile: Profile
  options: Options
  onProfileChange: (profile: Profile) => void
  onLogout: () => void
}

export function Workspace({ profile, options, onProfileChange, onLogout }: Props) {
  const [draft, setDraft] = useState('')
  const [ideas] = useState(() => suggestionsFor(new Date().getHours()))
  const [dialog, setDialog] = useState<'profile' | 'connect' | null>(null)
  const speak = useRef<(text: string) => void>(() => undefined)
  const onReply = useCallback((text: string) => speak.current(text), [])
  const genie = useGenie(onReply)
  const assistant = useAssistant()
  const { send, items, busy } = genie
  const voice = useVoice(send)
  useEffect(() => {
    speak.current = voice.speakReply
  }, [voice.speakReply])

  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, and React would try to call it as a cleanup.
    void end.current?.scrollIntoView({ block: 'end' })
  }, [items])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const text = draft.trim()
    if (!text || busy) return
    setDraft('')
    void send(text)
  }

  const renderItem = (item: ChatItem) => {
    if (item.kind === 'user') return <p className="bubble mine">{item.text}</p>
    if (item.kind === 'update') return <p className="update">{item.text}</p>
    const { preview, choices } = item
    return (
      <div className="genie">
        <ToolTrace steps={item.steps} />
        {item.text ? (
          <p className={item.failed ? 'bubble error' : 'bubble'}>{item.text}</p>
        ) : (
          busy && item === items.at(-1) && <p className="bubble thinking">Genie is thinking…</p>
        )}
        {choices && (
          <DishCards
            choices={choices}
            cart={genie.cart}
            busy={busy}
            onAdd={(dish, replaceCart) =>
              void genie.editCart(api.addDish(dish.dish_id, replaceCart, choices.avoid_allergens))
            }
          />
        )}
        {preview && (
          <PreviewCard
            preview={preview}
            live={preview.confirmation_id === genie.liveConfirmation}
            busy={busy}
            onConfirm={() => void send('Yes, place it', preview.confirmation_id)}
          />
        )}
      </div>
    )
  }

  return (
    <div className="workspace">
      <header className="topbar">
        <Brand />
        <button type="button" className="profile-chip" onClick={() => setDialog('profile')}>
          {DIET_LABELS[profile.diet] ?? profile.diet} · {profile.locality}, {profile.city}
          {profile.allergens.length > 0 && ` · no ${profile.allergens.map(allergenLabel).join(', ')}`}
        </button>
        <nav>
          <button type="button" className="assistant" onClick={() => setDialog('connect')}>
            {assistant ? (
              <>
                <span className="dot" data-active={isActive(assistant)} aria-hidden="true" />
                {assistant.name} connected <span className="muted">· {lastUsed(assistant)}</span>
              </>
            ) : (
              'Connect an assistant'
            )}
          </button>
          <button type="button" onClick={onLogout}>
            Log out
          </button>
        </nav>
      </header>

      <main className="chat">
        <div className="messages" role="log" aria-live="polite">
          {items.length === 0 && (
            <div className="welcome">
              <h1>Hi {profile.name.split(' ')[0]}, what are you in the mood for?</h1>
              <div className="chips">
                {ideas.map((idea) => (
                  <button key={idea} type="button" className="chip" onClick={() => void send(idea)}>
                    {idea}
                  </button>
                ))}
              </div>
            </div>
          )}
          {items.map((item) => (
            <div key={item.id}>{renderItem(item)}</div>
          ))}
          <div ref={end} />
        </div>
        {(genie.error ?? voice.problem) && (
          <p className="error" role="alert">
            {genie.error ?? voice.problem}
          </p>
        )}
        <form className="composer" onSubmit={submit}>
          <input
            aria-label="Message Genie"
            placeholder={voice.listening ? 'Listening…' : 'Order in English, Hindi or Hinglish'}
            value={voice.listening ? voice.transcript : draft}
            readOnly={voice.listening}
            maxLength={2000}
            onChange={(e) => setDraft(e.target.value)}
          />
          {voiceSupported && (
            <>
              <button
                type="button"
                className="icon"
                aria-label={`Voice language: ${voice.language === 'hi-IN' ? 'Hindi' : 'English'}. Switch`}
                onClick={() => voice.setLanguage(voice.language === 'hi-IN' ? 'en-IN' : 'hi-IN')}
              >
                {voice.language === 'hi-IN' ? 'हि' : 'EN'}
              </button>
              <button
                type="button"
                className="icon"
                aria-pressed={voice.listening}
                aria-label={voice.listening ? 'Stop listening' : 'Speak your order'}
                disabled={busy}
                onClick={voice.listening ? voice.stop : voice.start}
              >
                <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                  <path
                    d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm6-3a6 6 0 0 1-12 0M12 18v3"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                  />
                </svg>
              </button>
            </>
          )}
          <button className="primary" disabled={busy || !draft.trim()}>
            Send
          </button>
        </form>
      </main>

      <SidePanel
        cart={genie.cart}
        order={genie.order}
        busy={busy}
        onQuantity={(dishId, quantity) => void genie.editCart(api.setQuantity(dishId, quantity))}
        onReview={() => void send('Please preview my order')}
        onCancelOrder={(orderId) => void genie.cancelOrder(orderId)}
      />

      {dialog === 'profile' && (
        <ProfileDialog profile={profile} options={options} onSaved={onProfileChange} onClose={() => setDialog(null)} />
      )}
      {dialog === 'connect' && <ConnectDialog assistant={assistant} onClose={() => setDialog(null)} />}
    </div>
  )
}
