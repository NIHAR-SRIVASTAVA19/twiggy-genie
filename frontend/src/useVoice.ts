import { useCallback, useEffect, useRef, useState } from 'react'

interface RecognitionResultEvent {
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>
}

interface Recognition {
  lang: string
  interimResults: boolean
  onresult: ((event: RecognitionResultEvent) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type RecognitionConstructor = new () => Recognition

const speechWindow = window as unknown as {
  SpeechRecognition?: RecognitionConstructor
  webkitSpeechRecognition?: RecognitionConstructor
}
const RecognitionClass = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition

export type VoiceLanguage = 'en-IN' | 'hi-IN'
export const voiceSupported = RecognitionClass !== undefined

/** Speech in through the browser's recogniser, speech out through its synthesiser. */
export function useVoice(onHeard: (text: string) => void) {
  const [language, setLanguage] = useState<VoiceLanguage>('en-IN')
  const [listening, setListening] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const recognition = useRef<Recognition | null>(null)
  // Replies are read aloud only when the user spoke the question.
  const replyAloud = useRef(false)

  const start = useCallback(() => {
    if (!RecognitionClass) return
    speechSynthesis.cancel()
    const session = new RecognitionClass()
    session.lang = language
    session.interimResults = true
    let heard = ''
    session.onresult = (event) => {
      heard = Array.from(event.results, (result) => result[0].transcript).join('')
      setTranscript(heard)
    }
    session.onerror = (event) => {
      if (event.error === 'not-allowed') setProblem('Allow microphone access in your browser to order by voice.')
      else if (event.error !== 'aborted') setProblem('I could not hear that. Please try again.')
    }
    session.onend = () => {
      setListening(false)
      setTranscript('')
      if (heard.trim()) {
        replyAloud.current = true
        onHeard(heard.trim())
      }
    }
    recognition.current = session
    setProblem(null)
    setListening(true)
    session.start()
  }, [language, onHeard])

  const stop = useCallback(() => recognition.current?.stop(), [])

  const speakReply = useCallback(
    (text: string) => {
      if (!replyAloud.current) return
      replyAloud.current = false
      const utterance = new SpeechSynthesisUtterance(text.replaceAll('₹', 'rupees '))
      utterance.lang = /[\u0900-\u097F]/.test(text) ? 'hi-IN' : language
      speechSynthesis.speak(utterance)
    },
    [language],
  )

  useEffect(
    () => () => {
      recognition.current?.abort()
      speechSynthesis.cancel()
    },
    [],
  )

  return { language, setLanguage, listening, transcript, problem, start, stop, speakReply }
}
