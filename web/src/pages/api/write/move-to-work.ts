/**
 * POST /api/write/move-to-work with `{ "ids": ["task-YYYYMMDD-NNN", ...] }`, 1 to 50 ids.
 *
 * Moves work tasks out to the archive in one commit, all inside
 * `automations/scripts/web_write.py`, which refuses the whole list if one id is not an
 * open work task. The checks in front of it are in `src/lib/chat/write-request.ts`.
 */
import type { APIRoute } from 'astro'
import { isTaskId } from '../../../lib/chat/ids'
import { handleWrite, own } from '../../../lib/chat/write-request'

export const prerender = false

export const POST: APIRoute = ({ request }) =>
  handleWrite(request, 'move-to-work', (body) => {
    const ids = own(body, 'ids')
    return Array.isArray(ids) && ids.length > 0 && ids.length <= 50 && ids.every(isTaskId) ? (ids as string[]) : null
  })
