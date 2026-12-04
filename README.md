# Avalon LLM arena: game logs

Games of *The Resistance: Avalon* played by language models (and some trained bots), with table talk, under a
Python moderator. Each player decision is one isolated model call that sees only its own seat's view of the game.
The arena code lives in a separate repository (`PA_dataset/llm_arena`); this repository holds only the exported games.

| File | What |
|---|---|
| `runs.csv`, `games.csv` | One row per run / per game across all runs (roles, players, winner, missions, settings, tokens) |
| `runs/<run>/config.json` | The run's settings per condition and hashes of the code that played it |
| `runs/<run>/<condition>/<game>.json` | One game, readable: setup, then missions → proposals → chat, team, votes → result, then the evil talk and the shot |
| `runs/<run>/{proposals,votes,chat,missions,decisions}.csv` | The same games as tables, for pandas / SQL |
| `runs/<run>/prompts/<condition>/<Role>.md` | Example system prompt per role |
| `runs_meta.json` | Hand-written run labels and notes, read by the export |

Seats are numbered from 1, as the players saw them. Field-by-field description: [SCHEMA.md](SCHEMA.md). A planned chat-room viewer: [docs/VIEWER_SPEC.md](docs/VIEWER_SPEC.md).

**Run status.** `experiment` runs are the ones to analyse; `measurement` runs measured usage on a few games;
`test` and `archived` runs are early or superseded setups (for example stateless memory) and are kept for the record.

## Quick look

```python
import pandas as pd
g = pd.read_csv("games.csv", dtype={"game_id": str})
votes = pd.read_csv("runs/experiment_sonnet/votes.csv", dtype={"game_id": str})
g = g[g.status == "experiment"]
print(g.groupby("condition").winner.value_counts(normalize=True).unstack())
```

Within a run, every condition plays the same deals (`deal_seed`, `deal_id`: same roles in the same seats, same first
leader), so conditions compare game for game on matching `deal_id`.

## Updating

```bash
python tools/export.py            # copy new games from the arena (only changed files are written)
python tools/export.py --check    # show what would change
python tools/export.py --push     # export, commit and push
```

The source folder comes from `--src`, the `ARENA_RUNS_DIR` environment variable, or `config.local.json`
(copy `config.example.json`; it is not committed, so local paths stay local). The export only reads the source,
turns each game's event log into the JSON and tables above, keeps one example system prompt per role instead of
every prompt sent, skips unfinished games, and removes local file paths.
To label a new run, add it to `runs_meta.json` before exporting (unlabelled runs export as `unlabelled`).

## License

Data: CC BY 4.0. `tools/`: MIT.
