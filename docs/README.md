# Documentation

> [!IMPORTANT]
> **The code has moved to [ferreol-denaurois/my-trading-platform](https://github.com/ferreol-denaurois/my-trading-platform).** That repository is private: the link shows "404" until you have been given access. Ask Ferreol de Naurois for access. The folders and files these pages mention are there.

| Document | For | Content |
|---|---|---|
| [Trading Application: Developer Guide](Trading_Application_Developer_Guide.md) | Anyone new to the application | The five sections and every screen with its actions, service calls and a screenshot; the initial set; the timeline of the day; service conventions; deployment; folders; technology choices |
| [Scenarios](scenarios/README.md) | Developers building the agents | One document per scenario, in the same format |
| [How an Agent Build Scenario Is Built](Scenario_Building_Method.md) | Anyone adding a scenario, here or in another project | The principles, the eleven steps and the checklist |

Each document is one Markdown page that GitHub displays directly, with its screenshots in the `img` folder next to it. GitHub builds
the table of contents of a page: use the outline button at the top right of the page. The pages link to each other.

Suggested order: the guide first (sections "What the Application Is" and "How It Is Organized", then the screens of your scenario),
then the scenario document, then [`app/README.md`](../app/README.md) for the detail of the service calls.

The documents are exports of living documents, taken on December 20, 2026; the sixth and seventh scenarios were added on December 21, 2026 and the screenshots of the Custody and Market Events screens in the guide predate them. The code and its current technical reference are in the new repository.
