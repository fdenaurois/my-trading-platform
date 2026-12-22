# Documentation

| Document | For | Content |
|---|---|---|
| [Trading Application: Developer Guide](Trading_Application_Developer_Guide.md) | Anyone new to the application | The five sections and every screen with its actions, service calls and a screenshot; the initial set; the timeline of the day; service conventions; deployment; folders; technology choices |
| [Scenarios](scenarios/README.md) | Developers building the agents | One document per scenario, in the same format |
| [Agent Factory Use Cases, Sample Deck](deck/Agent_Factory_Use_Cases_Sample_20261221_v3.pptx) (PowerPoint, 29 slides) | Anyone presenting the demo | Four slides for each of the seven scenarios: the work today, where agents play, the issues planted and the work on screen |
| [How an Agent Build Scenario Is Built](Scenario_Building_Method.md) | Anyone adding a scenario, here or in another project | The principles, the eleven steps and the checklist |

Each document is one Markdown page that GitHub displays directly, with its screenshots in the `img` folder next to it. GitHub builds
the table of contents of a page: use the outline button at the top right of the page. The pages link to each other.

Suggested order: the guide first (sections "What the Application Is" and "How It Is Organized", then the screens of your scenario),
then the scenario document, then `app/README.md` for the detail of the service calls.

The documents are exports of living documents, taken on December 20, 2026; the sixth and seventh scenarios were added on December 21, 2026 and the screenshots of the Custody and Market Events screens in the guide predate them. The technical reference in `app/README.md` and the module
headers in `app/trading_app` follow the code and take precedence where they differ.
