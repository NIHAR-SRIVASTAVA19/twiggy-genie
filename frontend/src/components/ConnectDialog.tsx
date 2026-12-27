import { useState } from 'react'
import { api } from '../api'
import { lastUsed } from '../assistant'
import type { Assistant } from '../types'
import { Dialog } from './Dialog'

function Snippet({ label, text }: { label: string; text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="snippet">
      <div>
        <strong>{label}</strong>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(text).then(() => setCopied(true))
          }}
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre>{text}</pre>
    </div>
  )
}

export function ConnectDialog({ assistant, onClose }: { assistant: Assistant | null; onClose: () => void }) {
  const [token, setToken] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const url = `${window.location.origin}/mcp`
  const cursor = JSON.stringify(
    { mcpServers: { twiggy: { url, headers: { Authorization: `Bearer ${token}` } } } },
    null,
    2,
  )

  return (
    <Dialog title="Order from your own assistant" onClose={onClose}>
      {assistant && (
        <p className="connected">
          {assistant.name} is connected to your account, {lastUsed(assistant)}.
        </p>
      )}
      <p>
        Twiggy is an MCP server. A token lets an assistant search, fill your cart and order as you, with the same diet,
        allergy and confirmation checks. It lasts 30 days, so treat it like a password.
      </p>
      {token ? (
        <>
          <Snippet label="Claude Code" text={`claude mcp add --transport http twiggy ${url} --header "Authorization: Bearer ${token}"`} />
          <Snippet label="Cursor (mcp.json)" text={cursor} />
          <Snippet label="Token only" text={token} />
        </>
      ) : (
        <button
          type="button"
          className="primary"
          onClick={() => {
            api.createMcpToken().then(
              (created) => setToken(created.token),
              () => setFailed(true),
            )
          }}
        >
          Create a token
        </button>
      )}
      {failed && <p className="error">Could not create a token. Please try again.</p>}
    </Dialog>
  )
}
