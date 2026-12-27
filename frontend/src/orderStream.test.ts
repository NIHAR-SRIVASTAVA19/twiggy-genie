import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { followOrder, SILENCE_MS } from './orderStream'
import type { Order } from './types'

class FakeSource {
  static all: FakeSource[] = []
  closed = false
  onmessage: ((event: { data: string }) => void) | null = null
  private ping = () => {}

  constructor() {
    FakeSource.all.push(this)
  }
  addEventListener(_: 'ping', listener: () => void) {
    this.ping = listener
  }
  close() {
    this.closed = true
  }
  sendPing() {
    this.ping()
  }
  sendStatus(status: string) {
    this.onmessage?.({ data: JSON.stringify({ status }) })
  }
}

let seen: string[]
const follow = () => followOrder('ord_1', (order: Order) => seen.push(order.status))

beforeEach(() => {
  seen = []
  FakeSource.all = []
  vi.useFakeTimers()
  vi.stubGlobal('EventSource', FakeSource)
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('a stalled stream is replaced and the order carries on to delivery', () => {
  follow()
  FakeSource.all[0].sendStatus('PREPARING')
  vi.advanceTimersByTime(SILENCE_MS)
  expect(FakeSource.all.map((s) => s.closed)).toEqual([true, false])
  FakeSource.all[1].sendStatus('DELIVERED')
  expect(seen).toEqual(['PREPARING', 'DELIVERED'])
  vi.advanceTimersByTime(SILENCE_MS * 3)
  expect(FakeSource.all).toHaveLength(2)
  expect(FakeSource.all[1].closed).toBe(true)
})

test('pings keep a quiet stream open', () => {
  follow()
  for (let i = 0; i < 5; i++) {
    vi.advanceTimersByTime(SILENCE_MS - 1)
    FakeSource.all[0].sendPing()
  }
  expect(FakeSource.all).toHaveLength(1)
})

test('stopping ends the stream for good', () => {
  follow()()
  vi.advanceTimersByTime(SILENCE_MS * 3)
  expect(FakeSource.all.map((s) => s.closed)).toEqual([true])
})
