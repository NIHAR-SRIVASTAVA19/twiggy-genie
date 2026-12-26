import { expect, test } from 'vitest'
import { readEvents } from './sse'

function streamOf(...chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

async function collect(stream: ReadableStream<Uint8Array>): Promise<unknown[]> {
  const events = []
  for await (const event of readEvents(stream)) events.push(event)
  return events
}

test('reassembles events split anywhere, even inside a multi-byte character', async () => {
  const bytes = new TextEncoder().encode('data: {"text":"₹343"}\n\n: keep-alive\n\ndata: {"text":"हाँ"}\n\n')
  const single = Array.from(bytes, (byte) => Uint8Array.of(byte))
  expect(await collect(streamOf(...single))).toEqual([{ text: '₹343' }, { text: 'हाँ' }])
  expect(await collect(streamOf(bytes))).toHaveLength(2)
})

test('ignores an unfinished trailing event', async () => {
  expect(await collect(streamOf(new TextEncoder().encode('data: {"a":1}\n\ndata: {"b"')))).toEqual([{ a: 1 }])
})
