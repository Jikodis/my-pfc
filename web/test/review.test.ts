import { describe, expect, it } from 'vitest'
import { answersPrompt, buildAnswers, isEmpty } from '../src/lib/review'

describe('buildAnswers', () => {
  it('leaves out blank rows and prompts and trims the rest', () => {
    const answers = buildAnswers('focus-repick', {
      choices: { 'focus-1': 'Keep', 'focus-2': '' },
      notes: { 'focus-1': '  ', 'focus-3': ' smaller target ' },
      prompts: { why: '\n', 'new-focuses': 'Reading, Growth' },
    })
    expect(answers).toEqual({
      review: 'focus-repick',
      choices: { 'focus-1': 'Keep' },
      notes: { 'focus-3': 'smaller target' },
      prompts: { 'new-focuses': 'Reading, Growth' },
    })
    expect(isEmpty(answers)).toBe(false)
  })

  it('carries the rows the form showed', () => {
    expect(buildAnswers('hypotheses-review', { choices: {}, notes: {}, prompts: {} }, ['h1', 'h2']).shown)
      .toEqual(['h1', 'h2'])
  })

  it('is empty when nothing was answered', () => {
    expect(isEmpty(buildAnswers('life-wheel', { choices: { a: '' }, notes: {}, prompts: { b: ' ' } }))).toBe(true)
  })
})

describe('answersPrompt', () => {
  it('is the review command with the answers as one line of JSON', () => {
    const answers = buildAnswers('vision-activation', {
      choices: { 'tidy-home': 'Lean in' }, notes: {}, prompts: { why: 'Walking\nwith friends' },
    })
    expect(answersPrompt(answers)).toBe(
      '/pfc-review vision-activation answers {"review":"vision-activation","choices":{"tidy-home":"Lean in"},"notes":{},"prompts":{"why":"Walking\\nwith friends"}}',
    )
  })

  it('keeps a typed brace placeholder as typed', () => {
    const answers = buildAnswers('life-wheel', { choices: {}, notes: { health: '{id}' }, prompts: {} })
    expect(answersPrompt(answers)).toContain('"health":"{id}"')
  })
})
