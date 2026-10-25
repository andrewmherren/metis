# Documentation

Split by who reads it. Each folder starts with a README listing its pages.

| Folder | For | Covers |
|---|---|---|
| [developer/](developer/README.md) | Agents and engineers changing the code | Setup, architecture, each area of the code, tests, a code review roadmap |
| [product/](product/README.md) | The product team, and support | What the app does and why, every feature, the admin dashboard, the rules it runs by |
| [cloud/](cloud/README.md) | Whoever runs it on AWS | What runs where, the infrastructure, first deployment, operations |
| [support/](support/README.md) | Whoever answers learners | Where requests come from, troubleshooting, alarms, account and data requests |
| [customer/](customer/README.md) | The people learning with the app | Getting started, learning, courses, the account, questions |
| [compliance/](compliance/README.md) | Audits | Where security, privacy and data handling are documented |
| [reviews/](reviews/) | Reference | Dated security, architecture and GDPR reviews, with their findings |

*Why* each decision was made: [TECH_SPEC.md](../TECH_SPEC.md). How the project got here: [history/timeline.md](../history/timeline.md).

## Writing these

- Plain words, short sentences. A one-dollar word over a ten-dollar one; one sentence where one will do.
- Write for the folder's reader. Customer pages describe the default behavior and never mention feature flags, code or settings.
- Each fact lives in one place; link to it rather than repeat it.
- Use the app's own labels, in bold, exactly as the screen shows them.
- Diagrams in Mermaid, where a flow is easier seen than read.
- When the code changes what a page says, change the page in the same branch.
