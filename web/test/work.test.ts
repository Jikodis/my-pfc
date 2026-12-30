import { describe, expect, it } from 'vitest'
import { projectTasks } from '../src/lib/sort'
import { checklist, workLede } from '../src/lib/work'

describe('the Work tab', () => {
  it('copies tasks as a checklist with their notes under them', () => {
    expect(checklist([{ description: 'Send the report', notes: 'To the team\n\nBy noon' }, { description: 'Book a room', notes: null }]))
      .toBe('- [ ] Send the report\n  To the team\n  By noon\n- [ ] Book a room')
  })

  it('counts in words that agree', () => {
    expect(workLede(1)).toContain('1 work task.')
    expect(workLede(2)).toContain('2 work tasks.')
    expect(workLede(0)).toContain('No work tasks.')
  })
})

describe('projectTasks', () => {
  it('puts the next step first, then lesson order, then the rest as they came', () => {
    const tasks = [{ id: 'a' }, { id: 'c', sequence: 3 }, { id: 'b', sequence: 2 }, { id: 'n' }]
    expect(projectTasks(tasks, 'n').map((t) => t.id)).toEqual(['n', 'b', 'c', 'a'])
    expect(projectTasks(tasks).map((t) => t.id)).toEqual(['b', 'c', 'a', 'n'])
  })
})
