/**
 * The home page's day rating (`src/pages/index.astro`).
 *
 * Each write posts to its `/api/write/*` route with the guard headers and puts the
 * reply into words with `outcome` from `src/lib/write-ui.ts`; a saved change reloads
 * the page so it shows the new state. It decides nothing: what the page offers came
 * from Python.
 */
import { rateRequest, type Ratings } from '../lib/day'
import { WRITE_HEADERS, outcome, type Outcome } from '../lib/write-ui'

async function post(url: string, body: string): Promise<Outcome> {
  let status: number | null = null
  let reply: unknown = null
  try {
    const response = await fetch(url, { method: 'POST', headers: WRITE_HEADERS, body })
    status = response.status
    reply = await response.json().catch(() => null)
  } catch {
    status = null
  }
  return outcome(status, reply)
}

function say(near: Element, result: Outcome): void {
  const status = near.parentElement?.querySelector<HTMLElement>('.day-status')
  if (!status) return
  status.textContent = result.text
  status.className = `day-status sub write-${result.tone}`
}

/** After a saved change: reload to show the new state. */
function afterSave(result: Outcome): boolean {
  if (result.reloadAfterMs === null) return false
  setTimeout(() => window.location.reload(), result.reloadAfterMs)
  return true
}

// --- The rating ---

function ratingBlock(rate: HTMLElement): void {
  const saveButton = rate.querySelector<HTMLButtonElement>('.rate-save')
  const chosen: Partial<Record<string, string>> = {}

  const ratings = (): Ratings | null => {
    const n = (k: string) => (chosen[k] ? Number(chosen[k]) : NaN)
    const [energy, mood, focus] = [n('energy'), n('mood'), n('focus')]
    if (![energy, mood, focus].every(Number.isInteger)) return null
    return {
      energy, mood, focus,
      ...(chosen.hyperfocused ? { hyperfocused: chosen.hyperfocused === 'yes' } : {}),
    }
  }

  rate.addEventListener('click', (event) => {
    const tap = (event.target as Element).closest<HTMLButtonElement>('button[data-rate]')
    if (!tap) return
    const key = tap.dataset.rate ?? ''
    // A second tap on the chosen answer clears it, so an optional answer can be taken back.
    const again = chosen[key] === tap.dataset.value
    chosen[key] = again ? undefined : tap.dataset.value
    for (const b of rate.querySelectorAll<HTMLButtonElement>(`button[data-rate="${key}"]`)) {
      b.setAttribute('aria-pressed', String(!again && b === tap))
    }
    if (saveButton) saveButton.disabled = ratings() === null
  })

  saveButton?.addEventListener('click', async () => {
    const r = ratings()
    const date = rate.dataset.rateDate
    if (!r || !date) return
    saveButton.disabled = true
    saveButton.textContent = 'Saving...'
    const result = await post('/api/write/rate-day', rateRequest(date, r))
    say(saveButton, result)
    if (!afterSave(result)) {
      saveButton.textContent = 'Save rating'
      saveButton.disabled = false
    }
  })
}

for (const rate of document.querySelectorAll<HTMLElement>('.rate')) ratingBlock(rate)
