---
trigger: always_on
---

# Documentation Sync Standard

Whenever any code, database schema, API endpoint, dependency, or environment variable change is made in this repository, you MUST review and update the three project documentation files to keep them accurate and in sync:

1. `docs/01_MANAGEMENT_PROJECT_PLAN.md` — Update scope, milestones/phases, architecture overview, risks, or success criteria if features, integrations, or delivery status changed.
2. `docs/02_DEVELOPER_THEORETICAL_PLAN.md` — Update system architecture, sequence diagrams, database design, slot-filling/state-machine flows, or security/concurrency models if logic or data flows changed.
3. `docs/03_DEVELOPER_TECHNICAL_SETUP_GUIDE.md` — Update the file inventory, SQL migration scripts, environment variables, dependencies (`requirements.txt`), webhook/API reference, verification commands, or troubleshooting playbook if setup, configuration, or endpoints changed.

Do not consider a code change complete until the affected sections in these three documents have been updated.
