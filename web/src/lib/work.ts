/** The Work tab: the words it copies and shows. Which tasks are on it is Python's call (`work_ids`). */

/** Tasks as a Markdown checklist, each task's notes indented under it. */
export function checklist(tasks: { description: string; notes?: string | null }[]): string {
  return tasks.map((t) => {
    const notes = (t.notes ?? '').split('\n').filter((line) => line.trim() !== '')
    return [`- [ ] ${t.description}`, ...notes.map((line) => `  ${line}`)].join('\n')
  }).join('\n')
}

export function workLede(count: number): string {
  if (count === 0) return 'No work tasks. Say "this is a work task" when you add one.'
  return `${count} work ${count === 1 ? 'task' : 'tasks'}. Copy them into the system your job uses, then mark them moved.`
}
