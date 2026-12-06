# Project management

How Daelys was scoped, planned, delivered, tested and closed. Every document here uses the same requirement IDs
(FR, NFR), milestone IDs (M), backlog IDs (PB, TD), risk IDs (R, I) and defect IDs (D), so a claim in one can be
followed into the others.

| Document | Answers |
| --- | --- |
| [Project charter](PROJECT_CHARTER.md) | Why the project exists, its objectives, scope, constraints, roles and governance |
| [PRD](PRD.md) | Who it's for and exactly what it must do: 45 functional and 9 non-functional requirements, each with its status |
| [Roadmap](ROADMAP.md) | What's built, what's next and what's later |
| [Milestones](MILESTONES.md) | Eight completed milestones with their exit criteria and results; three upcoming |
| [Product backlog](PRODUCT_BACKLOG.md) | Epics, delivered user stories, the definition of done, the open backlog and technical debt |
| [Risk register](RISK_REGISTER.md) | 24 risks with likelihood, impact, mitigation and status; issues that happened |
| [QA report](QA_REPORT.md) | Test strategy, requirements coverage, results, defect log and what isn't verified |
| [Pre-deployment audit](PRE_DEPLOYMENT_AUDIT.md) | Every route, role and screen tested before deploying; issues with steps, fixes and verdict |
| [Closure report](CLOSURE_REPORT.md) | Objectives vs outcomes, scope changes, quality, lessons learned, handover and sign-off |

## How the documents connect

```mermaid
flowchart LR
    CH[Charter<br/>objectives O1–O5] --> PRD[PRD<br/>FR-01…FR-45]
    PRD --> BL[Backlog<br/>US · PB · TD]
    BL --> MS[Milestones<br/>M1…M11]
    MS --> RM[Roadmap]
    PRD --> QA[QA report<br/>coverage · defects D-01…]
    RR[Risk register<br/>R-01… · I-01…] --> BL
    QA --> CL[Closure report]
    MS --> CL
    RR --> CL
```

## The project in one table

| | |
| --- | --- |
| Build phase | 2026-11-04 to 2026-11-26: five sprints, an audit, a redesign and self-serve teams |
| Requirements | 43 of 45 functional requirements met; 2 need a deployment |
| Quality | 190 tests (189 passed, 1 skipped), 83% coverage, safety suite 11/11, CI green; pre-deployment audit: ready with warnings |
| Risk detection | Precision 1.00, recall 1.00, 2.64 days of warning (draft scenarios) |
| Open | Live-model measurement, independent labels, deployment, GitHub App, pilot (none needs money) |

## Where the process evidence lives

- Sprint specs, written before each sprint: [`docs/process/sprints/`](../process/sprints/)
- Verification gates and break-it checks: [`docs/process/verification/`](../process/verification/)
- Sprint reports with real output: [`docs/sprints/`](../sprints/)
- Decision log: [Technical decisions](../TECHNICAL_DECISIONS.md)
- Change history: [Changelog](../CHANGELOG.md)
