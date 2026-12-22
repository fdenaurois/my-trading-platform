# Trading Application

A local demo of a bank's capital markets systems, from the front office to finance, built as a place where external AI agents can do
work that people do by hand today. It replays one business day (Tuesday, December 15, 2026) of a fictional bank, Hargrove Bank, N.A.
Everything a person can see or do on a screen is also available through a JSON service.

All parties, people, identifiers, documents, prices and figures are fictional.

## Start Here

| If you want to | Read |
|---|---|
| Understand the application: sections, screens, actions, data, the day, deployment, technology | [Developer Guide](docs/Trading_Application_Developer_Guide.md) |
| Build an agent for one of the seven scenarios | [Scenarios](docs/scenarios/README.md) |
| Present the seven scenarios | [Sample deck](docs/deck/Agent_Factory_Use_Cases_Sample_20261221_v3.pptx) (PowerPoint, 29 slides) |
| Run the application | [Quick start](#quick-start) below, then [app/README.md](app/README.md) |
| Look up a service call or a module | [app/README.md](app/README.md) and the header of each module in `app/trading_app` |

## Quick Start

Python 3.10 or later and a current browser.

```
cd app
./run.sh
```

The first run creates a Python environment, loads the initial set and opens `http://127.0.0.1:7568`. The clock starts paused at 07:00:
press play, or jump forward. The Reset button reloads the initial set.

`run.sh` opens the browser with the macOS `open` command. On another system, create the environment, install `requirements.txt` and
run `python -m trading_app.server --port 7568` from `app`, then open the address in a browser (this path has not been tested).

## What Is Where

| Folder | Holds |
|---|---|
| [`docs/`](docs/README.md) | The developer guide, the seven scenario documents with their screenshots, and the sample deck |
| [`app/`](app/README.md) | The service (`trading_app/`), the browser interface (`static/`) and the start scripts |
| [`data/`](data/README.md) | The initial set as Parquet files (`base/`); the working copy is created locally (`work/`, not in the repository) |
| [`generator/`](generator/README.md) | The code that builds the initial set |
| [`inbox/`](inbox/README.md) | Drop folders: a file copied there is received by the application at the time of the clock |
| [`samples/`](samples/README.md) | Sample files to drop, by scenario |

## The Five Scenarios

| # | Scenario | Screen | Issues planted | Answer key |
|---|---|---|---|---|
| 1 | Flash to GL attestation | GL Postings and Close | 5 | `GET /api/day/issues?answer_key=1` |
| 2 | Client onboarding | Client Onboarding | 7 | `GET /api/onboarding/issues?answer_key=1` |
| 3 | Confirmation matching | Confirmation Matching | 8 | `GET /api/confirm/issues?answer_key=1` |
| 4 | Margin dispute | Collateral | 2 | `GET /api/margin/issues?answer_key=1` |
| 5 | Reconciliation break | Nostro Reconciliation | 2 | `GET /api/recon/issues?answer_key=1` |
| 6 | Failed trade management | Custody, Securities Fails | 5 | `GET /api/failcase/issues?answer_key=1` |
| 7 | Corporate actions | Market Events, Corporate Actions | 5 | `GET /api/ca/issues?answer_key=1` |

The issues are part of the day and replay after every reset. The answer keys are for testing and are not an input to the agents.

## Ground Rules for Agents

- An agent works through the service, the same way a person works through the screens
- Nothing is posted, sent or approved without a person: an agent proposes, a person decides
- Actions that need two people need two different names; the service refuses otherwise
- The application is local, with no sign-in: do not expose it on an open network
