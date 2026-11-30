# Schema (version 2)

**Seats are numbered from 1**, as players saw them ("Seat 1"). Lists of seats in CSV cells are space-separated.
Good roles: Merlin, Percival, Loyal, Tristan, Isolde. Evil: Assassin, Morgana, Mordred, Oberon, Minion.

```
runs.csv  games.csv                   indexes over all runs
runs/<run>/
  config.json                         the run's settings per condition
  run.log  errors.log                 the runner's log
  proposals.csv votes.csv chat.csv missions.csv decisions.csv    every game of the run, one table per kind
  prompts/<condition>/<Role>.md       example system prompt per role
  <condition>/<game>.json             one game, readable
```

The game JSON and the CSV tables hold the same games in two shapes; use whichever suits.

## runs.csv

`run_id`, `status` (`experiment`, `measurement`, `test`, `archived`, `unlabelled`; from `runs_meta.json`), `created`
(first start, local time), `conditions`, `games`, `models`, `notes`.

## games.csv

| Column | Meaning |
|---|---|
| `run_id`, `status`, `condition`, `game_id` | The game is `runs/<run_id>/<condition>/<game_id>.json` |
| `deal_seed`, `deal_id` | The deal (roles to seats, first leader); same deal = same setup in every condition of a run |
| `n`, `roles`, `players` | Players; role and player (model name or `bot:<policy>`) per seat, in seat order |
| `first_leader` | Seat that proposed first |
| `winner`, `how` | `good` / `evil`; `how` is `missions` (evil failed 3 missions), `assassin_hit` (good passed 3, the Assassin named Merlin: evil wins) or `assassin_miss` (good wins) |
| `missions` | One letter per mission played: `S` success, `F` fail |
| `assassin_target` | Seat the Assassin named (empty if no assassination) |
| `chat`, `advice`, `bot` | Talk on; good players (not Merlin) saw the model's evil estimate; bot settings (JSON) |
| `memory`, `effort` | `session` (one conversation per seat per game) or `stateless` (whole record every call); model effort |
| `calls`, `retries`, `fallbacks`, `refusals` | Model calls; re-asks after illegal answers; random legal moves used instead |
| `input_tokens`, `cache_read_tokens`, `output_tokens` | Totals over the game (input includes cached tokens) |
| `list_usd`, `minutes` | Cost at API list price (played on a subscription); wall-clock length |

## config.json

`run_id`, `status`, `notes`, `created`, `source_commit_at_export` (the arena repository's commit when exported, not
necessarily the one that played), and per condition: `settings` (model, roles, chat, bot, advice, memory, ...),
`weight` (share of deals in a mix), `code_hashes` (SHA-256 prefixes of the arena's code and prompts when the run
started; a run refuses to continue if gameplay files change) and `games`.

## Game `<game>.json`

```
{ schema_version, run_id, condition, game_id, deal_seed,
  setup:     { deal_id, n, first_leader, seats: [{seat, role, side, player}] },
  result:    { winner, how, missions: "SFFSS", assassination: {assassin, target, hit} | null },
  missions:  [ { mission,
                 proposals: [ { proposal, leader, team_size,
                                chat: [ {seat, type, text, to_seat?} ],     discussion before the team is named
                                team, approve: [seats], reject: [seats], approved } ],
                 result: { team, fails, success, fail_cards_by: [seats] } | null } ],
  evil_talk: [ {seat, type, text, to_seat?} ],     evil players' private talk before the shot
  usage:     { calls, retries, fallbacks, refusals, input_tokens, cache_read_tokens, output_tokens,
               list_usd, minutes, llm_seconds } }
```

Chat `type`: `speak`, `pass` (empty text), `ask` (the speaker calls on `to_seat`, who must answer next),
`answer` (`to_seat` = who asked). Only evil players are asked for mission cards; good cards are always success.

## Tables

All tables start with `condition`, `game_id`; `mission` and `proposal` place a row in the game.

| Table | One row per | Columns |
|---|---|---|
| `proposals.csv` | team proposal | `leader`, `team_size`, `team`, `approve`, `reject`, `approved` |
| `votes.csv` | seat × proposal | `seat`, `role`, `vote` (`approve` / `reject`) |
| `chat.csv` | chat turn | `phase` (`game` or `evil_talk`), `order` (within the proposal or the evil talk), `seat`, `role`, `type`, `to_seat`, `text` |
| `missions.csv` | mission played | `team`, `fails`, `success`, `fail_cards_by` |
| `decisions.csv` | player decision | `seat`, `role`, `player`, `kind` (`speak`, `answer`, `propose`, `vote`, `quest`, `evil_talk`, `assassinate`), `action` (JSON of what was played), `fallback`, `tries`, `errors`, `model`, tokens, `list_usd`, `seconds`, `notes` (the player's private memo, stateless runs only) |

## Prompts

`prompts/<condition>/<Role>.md` is the system prompt (rules, talk rules, role card) one seat with that role received
in the first game of that condition. Other games differ only in seat numbers and what the role was shown (for
example which seats Merlin sees as evil). The per-call game updates are not kept: they are the game record rendered
by the arena's `views.py` at the commit given by `code_hashes`.
