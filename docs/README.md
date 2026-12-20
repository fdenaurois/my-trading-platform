# Documentation

| Document | For | Content |
|---|---|---|
| [Trading Application: Developer Guide](Trading_Application_Developer_Guide.md) | Anyone new to the application | The five sections and every screen with its actions, service calls and a screenshot; the initial set; the timeline of the day; service conventions; deployment; folders; technology choices |
| [Scenarios](scenarios/README.md) | Developers building the agents | One document per scenario, in the same format |

Each document is one Markdown page that GitHub displays directly, with its screenshots in the `img` folder next to it. GitHub builds
the table of contents of a page: use the outline button at the top right of the page. The pages link to each other.

Suggested order: the guide first (sections "What the Application Is" and "How It Is Organized", then the screens of your scenario),
then the scenario document, then `app/README.md` for the detail of the service calls.

The documents are exports of living documents, taken on December 20, 2026. The technical reference in `app/README.md` and the module
headers in `app/trading_app` follow the code and take precedence where they differ.
