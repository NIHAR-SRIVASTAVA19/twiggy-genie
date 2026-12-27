import { expect, test } from 'vitest'
import { isActive, lastUsed } from './assistant'

test.each([
  [5, true, 'active now'],
  [119, true, 'active now'],
  [120, false, 'used 2 min ago'],
  [3 * 3600, false, 'used 3 h ago'],
  [50 * 3600, false, 'used 2 d ago'],
])('an assistant last seen %i seconds ago', (seconds_ago, active, text) => {
  const assistant = { name: 'Claude Code', seconds_ago }
  expect(isActive(assistant)).toBe(active)
  expect(lastUsed(assistant)).toBe(text)
})
