/**
 * POST /api/write/unchoose with `{ "date": "YYYY-MM-DD", "id": "task-YYYYMMDD-NNN" }`.
 *
 * Takes the task off that day's "On it" line, back to the menu,
 * and commits, all inside `automations/scripts/web_write.py`, which decides which
 * days and tasks it takes. The checks in front of it are in `src/lib/chat/write-request.ts`.
 */
import type { APIRoute } from 'astro'
import { isTaskId } from '../../../lib/chat/ids'
import { handleWrite, own } from '../../../lib/chat/write-request'
import { isIsoDate } from '../../../lib/dates'

export const prerender = false

export const POST: APIRoute = ({ request }) =>
  handleWrite(request, 'unchoose', (body) => {
    const date = own(body, 'date')
    const id = own(body, 'id')
    return isIsoDate(date) && isTaskId(id) ? [date, id] : null
  })
