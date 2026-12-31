# Workflows

Visual documentation of how the productivity system works. Diagrams use Mermaid syntax.

## System Flow — Values to Tasks

The layers follow the VAVFPTH model (Values, Areas, Visions, Focus, Projects, Tasks, Habits). Links between layers are optional except Focus to Habits: every active focus names its vehicles (habits, or a project).

```mermaid
flowchart TD
    V[Values] --> AS[Areas + area statements]
    V --> Q[Questions]
    V --> PB[Vision Brainstorm]
    PB --> VI[Visions]
    AS --> VI
    VI --> F[Current Focus]
    AS --> F
    F --> H[Habits: vehicle habits]
    F --> P[Projects]
    PB --> P
    P --> T[Tasks]
    T --> DF[Daily task menu]
```

## Daily Flow — the evening spine

```mermaid
flowchart TD
    A[Evening Check-in] --> B[Rate + log today: energy, focus, mood, habits]
    B --> C[The one review up now: at most 3 rows]
    C --> D[Trickle Current Focus into view]
    D --> E[Look at tomorrow's task menu]
    E --> F[Commit and push]
```

The optional web home page, the Trello board and the reMarkable pages run parts of the same loop with buttons, ticks or ink (rate the day, log habits, choose a task, answer the due review). They write the same files, so anything already done there is not asked again in the check-in.

## Rolling Reviews Flow

The old weekly and monthly ritual reviews are folded into a rolling ledger (`data/review-ledger.ndjson`). Every surface shows the same one review as a form of at most 3 rows, picked by `automations/scripts/review_forms.py`.

```mermaid
flowchart TD
    A[Ledger: reviews, each with cadence, mode and last_done] --> B{Is a big review's window open?}
    B -->|Yes| C[Its next unanswered part]
    B -->|No| F{Did an agent run leave a flag?}
    F -->|Yes| G[The flag, as one row]
    F -->|No| D[A due one: never done first, then the tiers take turns]
    C --> E[Show at most 3 rows: chat, web, or reMarkable]
    G --> E
    D --> E
    E --> H{What does the user do?}
    H -->|Answers| I[Apply the answers, stamp it]
    H -->|Skip| J[Stamp it, no other writes]
    H -->|Walks away| K[Not stamped: it is up again next time]
```

## Hypothesis Testing Flow

```mermaid
flowchart TD
    A[Observe pattern in day tracking] --> B[Form hypothesis]
    B --> C[Design simple test]
    C --> D[Track for 1-2 weeks]
    D --> E[Analyze results]
    E --> F{Confirmed?}
    F -->|Yes| G[Document finding, adjust habits]
    F -->|No| H[Document finding, try new hypothesis]
```
