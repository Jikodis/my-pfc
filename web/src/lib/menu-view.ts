import type { NeedsYouRow } from './computed'

/** Which day a drawn menu is for (`src/components/TaskMenu.astro`). */
export type MenuDay = 'today' | 'tomorrow'

/**
 * How a day's "On it" line is drawn. In the evening tomorrow's line repeats today's
 * chosen tasks that are not done yet, so it has no buttons: each task keeps its one
 * Done on today's line. Which rows are on it is Python's call (`home_data.py`).
 */
export const onItView = (day: MenuDay): { heading: string; buttons: boolean } =>
  day === 'today' ? { heading: 'On it today', buttons: true } : { heading: 'On it tomorrow', buttons: false }

/** What needs you without the rows Python tagged `on_menu`: a task on today's menu shows once, on its menu row. */
export const needsYouRows = <T extends Pick<NeedsYouRow, 'on_menu'>>(rows: T[]): T[] => rows.filter((r) => !r.on_menu)
