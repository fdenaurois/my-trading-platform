# Trading Application: Documentation

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access.

A local demo of a bank's capital markets systems, from the front office to finance, built as a place where external AI agents can do
work that people do by hand today. It replays one business day (Tuesday, December 15, 2026) of a fictional bank, Hargrove Bank, N.A.
Everything a person can see or do on a screen is also available through a JSON service.

All parties, people, identifiers, documents, prices and figures are fictional.

## Start Here

| If you want to | Read |
|---|---|
| Understand the application: sections, screens, actions, data, the day, deployment, technology | [Developer Guide](docs/Trading_Application_Developer_Guide.md) |
| Understand the seven agent scenarios | [Scenarios](docs/scenarios/README.md) |
| See how a scenario is built | [How an Agent Build Scenario Is Built](docs/Scenario_Building_Method.md) |
| Run the application, or build an agent | The [new repository](https://github.com/ferreol-denaurois/my-trading-platform) (access needed) |

## What Is Still Here

The documentation, with its screenshots. The code, the data, the drop folders, the sample files and the sample deck are no longer in this repository.
The README files of the former code folders are kept as reference: [app](app/README.md), [data](data/README.md), [generator](generator/README.md), [inbox](inbox/README.md), [samples](samples/README.md).

These pages are as of December 21, 2026. The new repository holds the current version; scenarios 1 (Flash to GL) and 4 (Margin Dispute) have changed there since.

## The Seven Scenarios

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
