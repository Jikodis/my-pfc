/** How a day's "On it" line is drawn, and which needs-you rows the page leaves to the menu. */
import { describe, expect, it } from 'vitest'
import { needsYouRows, onItView } from '../src/lib/menu-view'

describe('onItView', () => {
  it('today has the buttons', () => {
    expect(onItView('today')).toEqual({ heading: 'On it today', buttons: true })
  })
  it('tomorrow repeats unfinished tasks, so it has none', () => {
    expect(onItView('tomorrow')).toEqual({ heading: 'On it tomorrow', buttons: false })
  })
})

describe('needsYouRows', () => {
  it('drops a row that is on the menu and keeps the others, a focus included', () => {
    const rows = [{ id: 'a', on_menu: true }, { id: 'b', on_menu: false }, { id: 'focus' }]
    expect(needsYouRows(rows).map((r) => r.id)).toEqual(['b', 'focus'])
  })
})
