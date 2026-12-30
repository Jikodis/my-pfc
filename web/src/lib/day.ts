/**
 * The bodies the home page's day controls post: the day rating.
 *
 * It decides nothing. Every branch (the evening, a due review) comes
 * from Python through `getHome()` (`automations/scripts/home_data.py`).
 * `src/scripts/day-client.ts` does the posting.
 */
export type Ratings = { energy: number; mood: number; focus: number; hyperfocused?: boolean }

/** The rate-day body. The optional answer is sent only when tapped. */
export function rateRequest(date: string, r: Ratings): string {
  return JSON.stringify({
    date, energy: r.energy, mood: r.mood, focus: r.focus,
    ...(r.hyperfocused === undefined ? {} : { hyperfocused: r.hyperfocused }),
  })
}
