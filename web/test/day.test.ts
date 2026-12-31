import { describe, expect, it } from 'vitest'
import { rateRequest } from '../src/lib/day'

const d = '2025-10-31'

describe('rateRequest', () => {
  it('leaves out the optional answer when it was not tapped', () => {
    expect(JSON.parse(rateRequest(d, { energy: 3, mood: 4, focus: 2 }))).toEqual({ date: d, energy: 3, mood: 4, focus: 2 })
  })
  it('includes hyperfocused when tapped', () => {
    expect(JSON.parse(rateRequest(d, { energy: 3, mood: 4, focus: 2, hyperfocused: false })))
      .toEqual({ date: d, energy: 3, mood: 4, focus: 2, hyperfocused: false })
  })
})
