# PhreakBenchmarks

The evaluation playground of the Phreak harness.

| | |
|---|---|
| Layer | evaluation. Tooling beside the eight layers. |
| Owns | The fixed task suites. The metrics record schema. The run records of harness evaluations. |
| Must not | Carry harness behavior. Trust a self-reported metric. Hold a provider secret. |
| Depends on | nothing in code. The runner reads the journals of a PhreakHost node at run time. |
| Languages | Markdown, JSON, Python |

Phreak is an agentic harness. A model proposes. Deterministic code gates, executes and records. This repository holds the fixed task suites and the metrics that measure how the harness runs them. A model never writes a score here.

## Benchmark stats

The charts show the state of the suite and the harness parts under evaluation. No eval-run record exists yet. The runner is unimplemented. Design doc section 5 states the runner shape. Eval-run metrics appear here as runs land.

![Task coverage by class](docs/assets/tasks-coverage.svg)

![Roadmap progress](docs/assets/roadmap-progress.svg)

![Harness component coverage](docs/assets/harness-coverage.svg)

Regenerate the charts after a state change:

```powershell
python tools/render_charts.py
```

The charts render from `docs/state/readme-state.json`. That file is the single data source. The SVGs in `docs/assets/` update only through it.

## The method in one paragraph

A change to the harness is a candidate. Examples are a compaction rule, a delegation policy, a reservation rule or a dream stage. A run boots one composition of the harness on one node. The run executes one task suite. The runner reads only journals. It counts wall clock, meter rows, gate refusals, consent repeats, tool errors, retries, failed checks, compactions, delegation spawns and lane outcomes. Deterministic code folds these counts into one record. The record names the exact composition pins, the suite version, the model and the node. Two runs of one suite version compare through a delta table.

## What is here

- `docs/design.md` holds the design. It covers the task taxonomy, the metrics, the runner, the record shape, the PanAtlas mapping, the delegation scenarios, the limits and the standard-techniques alignment.
- `schema/metrics.v1.json` holds the JSON Schema of a run record in the v1 format. The format tag is `phreak.eval-run/v1`.
- `schema/metrics.v2.json` holds the JSON Schema of a run record in the v2 format. The format tag is `phreak.eval-run/v2`. New runs emit v2. The design doc states the migration rule.
- `tasks/` holds the task taxonomy and the task stubs.
- `docs/state/readme-state.json` holds the data behind the benchmark charts. The charts in `docs/assets/` render from it.
- `tools/check_prose.py` is the prose gate. It refuses semicolons, dashes of the em and en kinds, double hyphens and contractions in the documents.
- `tools/validate_json.py` validates the schema file and the task stubs by structure.
- `tools/render_charts.py` renders the chart SVGs from the state file.
- `check` is the one command. It runs both tools.

## Status

| Part | Specified | Implemented | Test-passing | Live-verified |
|---|---|---|---|---|
| Metrics record schema `phreak.eval-run/v1` | Yes | No | No | No |
| Metrics record schema `phreak.eval-run/v2` | Yes | No | No | No |
| Task taxonomy and task stubs | Yes | No | No | No |
| Runner | No | No | No | No |

## Check

```bash
./check
```

This box runs Windows. The bash script is a recorded skip on Windows. Run the two Python legs directly:

```powershell
python tools/check_prose.py
python tools/validate_json.py
```
