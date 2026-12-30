/**
 * Numbers with rules behind them come from the Python scripts, which already hold
 * the tested logic. This module runs a script and parses its JSON. Nothing here computes.
 */
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { REPO } from './repo'

/** Set PFC_PYTHON when the default python3 is not the interpreter that has the script dependencies. */
const PYTHON = process.env.PFC_PYTHON || 'python3'

export type Light = 'green' | 'yellow' | 'red'
export type HabitRow = {
  /** `title` is the short display name; `description` runs a paragraph and belongs in a tooltip. */
  id: string; cadence: 'daily' | 'monthly'; title: string; description: string; area: string | null
  frequency: number; started: string | null; completed: number; target: number; rate_pct: number; light: Light
  /** The streak the habit is on right now, counted in `run_unit`. Computed in web_data.py. */
  current_run: number
  run_unit: 'days' | 'months'
  /** The same run written out: `1 day`, `3 days`, `2 months`, or `none yet`. Print this. */
  run_label: string
  /** True when a script logs this habit, so nothing offers to log it by hand. */
  auto_derived: boolean
  /** Today's state from its latest log row (`habit_kinds.state`): `no_data` is a day the wearable sent nothing for. */
  state_today: 'done' | 'not_yet' | 'not_done' | 'no_data'
  /** True when today's latest log row for this habit says done. Computed in web_data.py. */
  logged_today: boolean
  /** The same for yesterday, and true for a habit that had not started by then, so nothing offers to log it. */
  logged_yesterday: boolean
}
/** A lever's light as one word. 'NO DATA' is what a lever with no reading gets. */
export type Mark = 'RED' | 'YELLOW' | 'GREEN' | 'NO DATA'

export type SlipItem = {
  item_type: 'project' | 'task'
  item_id: string
  signals: string[]
  detail: string
}

/** One habit's completion over the focus window, as focus_status.py reports it. */
export type FocusHabitRate = {
  habit_id: string
  completed: number
  target: number
  skipped: number
  rate: number
  cadence: 'daily' | 'monthly'
  light: Light
}
export type FocusStatus = {
  focus_id: string
  title: string
  tier: 'foundation' | 'pursuit' | 'consuming'
  code: string
  impact: 'high' | 'medium' | 'low'
  urgency: 'high' | 'medium' | 'low'
  parked: boolean
  /** 'parked' when the focus is parked, 'unknown' when no vehicle has a light yet. */
  status: Light | 'parked' | 'unknown'
  /** The average of every vehicle's share, 0 to 1; null when there is nothing to average. */
  rate: number | null
  primary: FocusHabitRate | null
  supporting: FocusHabitRate[]
  weeks_red: number
}

/** One task the home page offers, with the areas or values that make it worth doing. */
export type HomeTask = { id: string; title: string; why: string[] }
/** A deadline inside the needs-you window, shown on the menu row in place of a second row under What needs you. */
export type MenuFlag = { why: string; date: string } | null
/** A chosen task on a day's "On it" line. `from_yesterday`: chosen the day before and not done yet. */
export type OnItTask = HomeTask & { flag?: MenuFlag; from_yesterday: boolean }
/**
 * One day's task menu (`home_data.day_menu`). `stored` says the day's record already holds it.
 * `ranked` rows come strongest first, `quick` marking a short one; `back` rows are the rotating
 * back burner, each with the `label` that says why it is shown.
 */
export type HomeMenu = {
  date: string
  stored: boolean
  on_it: OnItTask[]
  ranked: (HomeTask & { flag?: MenuFlag; quick: boolean })[]
  back: (HomeTask & { flag?: MenuFlag; label: string })[]
}
/** One row of What needs you. `date` is the deadline (ISO) for the page to format. `on_menu`: the task is also on today's menu, so the page shows it only there. */
export type NeedsYouRow = { kind: string; id: string; title: string; why: string; date: string | null; on_menu?: boolean }
/** A habit as home_data.py lists it: every measured daily and monthly habit, with its log state. */
export type HomeHabit = Pick<HabitRow, 'id' | 'title' | 'description' | 'auto_derived' | 'cadence' | 'state_today' | 'logged_today' | 'logged_yesterday'> & {
  /** The page's name for it, acronyms spelled out; `title` is what the other surfaces show. */
  title_plain: string
}
/** The one hand-rated habit shown today (`home_data.hand_habit_of_day`): the light is the one you set, null when never answered. */
export type HandHabit = { id: string; title: string; light: Light | null; set_on: string | null; age: string | null }
/** A focus row: focus_status.py's status plus the active projects that name its vision. */
/** Python's call on a red that has held two weeks or more (`home_data.CHRONIC_DAYS`), and the worst such row in its group. */
export type Chronic = { chronic: boolean; chronic_lead: boolean }
export type HomeFocus = FocusStatus & Chronic & { projects: { id: string; name: string }[] }
/** One life-wheel area or household room in its latest snapshot. */
export type LightRow = { key: string; label: string; light: Light; note: string | null }
/** The latest snapshot of the life wheel or the household; `stale` is Python's call. */
export type LightSnapshot = { date: string | null; stale: boolean; rows: LightRow[] }
/** One item under a life area (`area_items.py`). `light` is null when it has no data yet. `hours` is per week this week, null for a status item. */
export type AreaItem = {
  id: string; title: string; kind: 'time' | 'status'; weight: number; hours: number | null
  light: Light | null; why: string; stale: boolean; ended: boolean; source: string | null
}
/** A life area: `light` is the items' rollup when `source` is `items`, else the manual life-wheel light (`manual`). `hours` is its committed hours this week. */
export type AreaRow = Omit<LightRow, 'light'> & {
  light: Light | null; manual: Light | null; source: 'items' | 'manual'; hours: number | null; items: AreaItem[]
  /** Why the area is its colour (home_data._area_why): the items behind it, or the manual note. */
  why: string
}
export type AreaSnapshot = { date: string | null; stale: boolean; rows: AreaRow[] }
/** Free waking hours (168 less the sleep item) against the time items' hours this week. */
export type Plate = { free: number; committed: number; pct: number | null; light: Light }
/** `status` is the registry word (`config/project_schema.yaml`): `active` or `parked` here. `critical` marks at most two active projects, listed first. */
export type HomeProject = {
  id: string; name: string; area: string | null; status: string; pct: number; critical: boolean
  next_task: { id: string; title: string } | null
  /** Active projects only (`project_gauges.py`): days since the last activity, and Python's call on whether it has stalled. */
  days_idle?: number | null
  stalled?: boolean
  /** Active projects only: stalled two weeks more (idle 28 days or more), and the worst such project. */
  chronic?: boolean
  chronic_lead?: boolean
}
export type Home = {
  date: string
  evening: boolean
  values: string[]
  questions: { n: number; text: string }[]
  /** One of the life questions, rotating daily. */
  question_of_day: { n: number; text: string } | null
  areas: AreaSnapshot
  /** Null when there are no area items. */
  plate: Plate | null
  /** Null while the rooms are parked (config/automation_config.yaml `household_parked`). */
  household: LightSnapshot | null
  visions: { id: string; title: string; area: string }[]
  vision_of_day: { id: string; title: string; value: string | null } | null
  /** Every focus, red first. */
  focus: HomeFocus[]
  /** The same focuses by tier, each with its `light` (or `unknown`, `parked`). */
  focuses: Record<'foundation' | 'pursuit' | 'consuming', (HomeFocus & { light: string })[]>
  /** Parked and resting focuses, off every list; `label` is `Parked` or `Resting until Mar 1`. */
  parked_focuses: { id: string; title: string; label: string }[]
  /** Every pursuit slot with a limit is full and one has been red four weeks or more. */
  repick_nudge: boolean
  /** Sundays only: ten minutes of the focus whose turn is next (`focus_slots.keep_alive`). */
  keep_alive: string | null
  focus_of_day: { id: string; title: string; vision: string | null; value: string | null } | null
  projects: { active: HomeProject[]; other: HomeProject[] }
  habits: HomeHabit[]
  hand_habit: HandHabit | null
  body: {
    sleep_hours: number | null; awake_minutes: number | null; broken_night: boolean
  }
  /** Last night's sleep levers and tonight's one move (`pulse.py`). `mark` is the light as one word. */
  pulse: {
    date: string
    /** `on` of `n`: nights on target over the last 30, null when the lever has no 30-day count. */
    levers: ({ label: string; value: string; target: string; tier: string; mark: Mark; on: number | null; n: number | null
      /** Red nights out of the last `nights` (at most 14) tracked nights; `chronic` is red last night and on at least half of them. */
      red_nights: number; nights: number
      /** The page's words: the lever name with acronyms spelled out, and the target without <= or >=. */
      label_plain: string; target_words: string } & Chronic)[]
    verdict_mark: Mark; verdict: string; move: string
  } | null
  /** How the last 30 days turned out (rating, energy, mood, focus, tasks done from the menu), red first. Sleep lives in `body`/`pulse`. */
  trends: { name: string; light: Light; why: string }[]
  rate_target: { date: string; unrated: boolean }
  welcome_back: boolean
  /** Every active Front-of-Mind anchor. */
  anchors: { id: string; title: string }[]
  /** The next seven days from the calendar cache. `start` is an ISO time, or null for an all-day event. */
  week: { date: string; events: { start: string | null; title: string }[] }[]
  needs_you: NeedsYouRow[]
  /** The one review up now, as its form (`review_forms.current_review`). */
  review: Review | null
  /** Today's menu, all day. */
  menu: HomeMenu
  /** Tomorrow's menu, from about 6 PM only. */
  tomorrow_menu: HomeMenu | null
  handoffs: HomeTask[]
  /** Each active project's next task, in the Projects band's order. */
  project_steps: { id: string; title: string; project_id: string; project: string; critical: boolean }[]
  /** Open task id to the project it is listed under: on Projects, off Tasks and the menu. */
  project_of: Record<string, string>
  /** Open tasks for the day job: on Work only. */
  work_ids: string[]
  /** When the calendar copy was written and when the Fitbit data last changed, as local time, or null. */
  week_fetched_at: string | null
  health_changed_at: string | null
  offer_open_day: boolean
  /** The one thing Python says to look at (a stale life wheel, a red focus, a stalled project), shown under What needs you, or null. */
  tour_look: { kind: 'stale_areas' | 'red_focus' | 'stalled_project'; title: string; detail: string; date: string | null } | null
  /** Last finished run of the daily sync (scripts/daily-sync.sh), from the last DONE line of its log. `last_run` is local ISO time. */
  daily_sync: { last_run: string | null; ok: boolean | null; stale: boolean }
  /** The sync failed, went stale, or never ran: Python's call, so the page lists it under What needs you. */
  sync_needs_look: boolean
}

/** How long a script gets before it is killed. Overridable so a test can use a short one. */
const TIMEOUT_MS = 20_000

/**
 * The sentence a panel shows when a script does not deliver.
 *
 * A killed process leaves stderr as the empty string, so `??` never fell back and the
 * panel read `... failed:` with nothing after it. `||` falls back on an empty string
 * too, and a timeout says so in words, because that is the one failure whose cause is
 * not in the output.
 */
function failed(scriptRelPath: string, err: unknown, timeoutMs: number): Error {
  const detail = err as { stderr?: unknown; code?: string }
  const reason = detail.code === 'ETIMEDOUT'
    ? `timed out after ${timeoutMs / 1000} seconds`
    : String(detail.stderr || (err as Error).message).slice(0, 300)
  return new Error(`${scriptRelPath} failed: ${reason}`)
}

function run(scriptRelPath: string, args: string[], timeoutMs: number): string {
  return execFileSync(PYTHON, [join(REPO, scriptRelPath), ...args], {
    cwd: REPO, encoding: 'utf8', timeout: timeoutMs, stdio: ['ignore', 'pipe', 'pipe'],
  })
}

/** The parse sits inside the try, so a script that exits 0 with junk names itself too. */
export function runPythonJson<T>(scriptRelPath: string, args: string[] = [], timeoutMs = TIMEOUT_MS): T {
  try {
    return JSON.parse(run(scriptRelPath, args, timeoutMs)) as T
  } catch (err) {
    throw failed(scriptRelPath, err, timeoutMs)
  }
}

/**
 * One row of a `choices` section: a task, a habit, a focus... `detail` may be empty.
 * `lines` asks for room for a longer note (the yearly review).
 */
export type ReviewRow = { id: string; title: string; detail: string; light?: string; lines?: number }
/**
 * A review form section (`automations/scripts/review_forms.py`). A `choices` section
 * gives every row the same options, one to pick; `options` empty with `note` true means
 * each row is answered by its note alone.
 */
export type ReviewSection =
  | { kind: 'choices'; title: string; options: string[]; rows: ReviewRow[]; note: boolean; hint: string | null }
  | { kind: 'prompt'; id: string; question: string; lines: number }
/** The one review up now, as a form of at most three rows. */
export type Review = {
  id: string; label: string; tier: string | null; mode: string; big: string | null
  intro: string; sections: ReviewSection[]
}

export const getSlipping = () => runPythonJson<SlipItem[]>('automations/scripts/revive_watchlist.py')
export const getHome = () => runPythonJson<Home>('automations/scripts/web_data.py', ['--home'])
/** The one due review (`review_forms.current_review`), or null when none is due. */
export const getReview = () => runPythonJson<Review | null>('automations/scripts/web_data.py', ['--review'])
