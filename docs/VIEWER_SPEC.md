# Game viewer: specification

Status: **not built**. This describes a static web page that replays an exported game as a chat room.

## Goal

Read one game the way the table experienced it: the talk as chat bubbles, with the moderator's announcements
(proposals, votes, mission results) between them, and optionally the hidden roles. It reads the data only and
needs no server code, build step or install.

## Data it reads

- `games.csv`: the list of games, used for the picker and the filters.
- `runs/<run>/<condition>/<game>.json`: the game (format in [SCHEMA.md](../SCHEMA.md), version 2). The viewer
  renders `setup`, `missions[].proposals[]`, `missions[].result`, `evil_talk` and `result`. It ignores unknown
  fields and shows a clear error if `schema_version` isn't one it supports.

Nothing else is needed. The CSV tables (`votes.csv` and the others) are for analysis and the viewer doesn't use them.

## Where it lives

```
viewer/
  index.html      the whole page: markup, CSS and JS inline, no external libraries
  data.js         written by tools/export.py (see "Opening it locally")
```

## Layout

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ Run ▾  Condition ▾  Game ▾      [◀ prev] [next ▶]      ☐ Reveal roles          │
├───────────────┬───────────────────────────────────────────────────────────────┤
│ Seats         │  ── Mission 1 · Proposal 1 · Leader Seat 1 · team of 2 ──     │
│ ● Seat 1      │  (2) Seat 2: Early game, little info. ...                     │
│ ● Seat 2      │  (3) Seat 3: Seat 2 claiming "I know I'm good" is odd ...     │
│ ● Seat 3      │      Seat 4 passes                                            │
│ ...           │  ▸ Seat 1 proposes Seats 1, 2                                 │
│               │  ▸ Approve 1 2 3 5 · Reject 4 · approved                      │
│ Score         │  ▸ Mission 1: success (0 fails)                               │
│ S F F S S     │  ...                                                          │
│ Result        │  ── Evil players only (private) ──                            │
│ evil wins     │  (3) Seat 3: I say shoot Seat 4 ...                           │
│ (assassin hit)│  ▸ Seat 1 (Assassin) names Seat 4 as Merlin: hit              │
└───────────────┴───────────────────────────────────────────────────────────────┘
```

At phone width the side panel moves above the chat and collapses to one line (seats as coloured chips, score).

## Elements

| Element | Source | Rendering |
|---|---|---|
| Section divider | each proposal | "Mission m · Proposal p · Leader Seat L · team of k" |
| Chat bubble | `chat[]` with `type` `speak` | Avatar with the seat number in the seat's colour, "Seat s", the text. Text is plain: escape it, never render it as HTML or Markdown |
| Pass | `type` `pass` | One small grey line, "Seat s passes". Option: hide passes |
| Question | `type` `ask` | Small line "Seat s asks Seat t", and the next `answer` bubble shows "↳ answering Seat s" |
| Proposal | `team` | Moderator line: "Seat L proposes Seats …" |
| Votes | `approve`, `reject`, `approved` | Moderator line with a chip per seat (✓ / ✗) and "approved" / "rejected". The 5th rejection ends the game |
| Mission result | `missions[].result` | Moderator line: success / fail, number of fails; with roles revealed, also who played fail cards |
| Evil talk | `evil_talk` | A separate section titled "Evil players only (private)" with a red accent, shown after the last mission |
| Shot | `result.assassination` | Moderator line: who was named, and hit / miss |
| Side panel | `setup`, `result` | Seats with colour and player (model or bot); score as S / F chips; winner and how |

**Seat colours:** one fixed colour per seat number (1–7), assigned in order, never by role, so colours don't give
roles away. They need enough contrast in light and dark mode. Seat number and name always appear next to the colour.

**Reveal roles (off by default):**
- Off: no role, side or fail-card owner appears anywhere, and the evil-talk section is collapsed behind
  "Show private evil talk".
- On: each avatar gets a role badge (blue for good, red for evil); the side panel lists roles; mission results
  name who played fail cards.
- The setting is remembered per viewer (in local storage, with a safe fallback when that's unavailable).

**Bots:** seats whose player starts with `bot:` get a small "bot" tag. Their "No comment." answers render normally.

## Navigation

- Pickers are filled from `games.csv`; filters by run `status` (default: `experiment` only), condition and winner.
- Prev / next steps through the games of the current filter.
- The URL holds the selection (`#run/condition/game`), so a link opens that game.
- Optional: **step mode**, which reveals one chat line or moderator line at a time (← / → keys), to read a game as it
  happened.
- Optional: **compare**, the same `deal_id` in two conditions side by side.

## Opening it

- **GitHub Pages** (public repo): serve the repository root; the page uses `fetch()` for `games.csv` and the game
  files with relative paths.
- **Locally**: browsers block `fetch()` from a page opened as a file. Two ways out, and the viewer supports both:
  1. `python -m http.server` in the repository root, then open `http://localhost:8000/viewer/`.
  2. `tools/export.py` also writes `viewer/data.js` (`window.ARENA_DATA = {games: [...], files: {path: game}}`).
     The page uses it when present, so double-clicking `index.html` works. Expect a few MB as games accumulate;
     if it grows past ~20 MB, split it per run (`viewer/data/<run>.js`, loaded on demand with a script tag).

## Not in scope

- Editing or annotating games.
- Statistics or charts (use the CSV tables).
- The per-call prompts (not exported).

## Done when

- Every game in `games.csv` opens without errors, including games with bot seats, silent games (no chat, only
  moderator lines), stateless runs and games that end on missions without a shot.
- With roles hidden, no role, side or fail-card owner can be found on the page, including in the HTML source of
  the rendered chat and in tooltips.
- Chat text containing `<`, `&`, quotes or very long words displays as plain text and doesn't break the layout.
- It works at 360 px width with no horizontal scroll, and in light and dark mode.
- It works opened from GitHub Pages, from `python -m http.server`, and by double-click with `data.js`.
