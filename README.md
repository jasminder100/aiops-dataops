# AIOps for Data Pipelines

When a data pipeline breaks, someone has to notice, read the logs, work out why, fix it, open a ticket and tell the right people. This project does the routine part of that automatically. It spots the failure, asks an AI model to explain the likely cause, fixes the safe cases on its own, and asks a person before touching anything risky.

I built it as a hands-on project to learn how incident response for data teams can be automated without losing human control. It is a working prototype that runs on simulated Airflow pipelines.

## Why I built this

Data pipelines fail all the time, and usually for boring reasons: a password expired, an API limit was hit, a cluster restarted, someone renamed a column upstream. The fixes are often simple, but finding the cause and doing the paperwork takes time, and it tends to happen at night. I wanted to see how much of that work a small system could take over, and where it should stop and hand the decision to a person.

## How it works

1. **Detect.** When an Airflow task fails, it reports the failure to the backend.
2. **Classify.** The backend works out what kind of failure it is (expired credentials, quota limit, cluster down, schema change, bad data, or a code bug). It uses simple rules first. If the rules can't tell, it asks an LLM.
3. **Explain.** An LLM writes a short summary of what probably went wrong and what to try. It also sees earlier incidents of the same type that were resolved.
4. **Act.** Low-risk fixes run automatically, and the pipeline is re-run through the Airflow API. Anything risky waits for a person to approve it.
5. **Track.** A ticket is created with a priority, an owner, the affected dashboards and an SLA timer. Tickets that stay open too long are escalated.
6. **Notify.** A Slack message goes out with the summary, suggested fixes and links.
7. **Record.** Every action is saved in an audit trail, and a dashboard shows pipeline health, open tickets and recovery times.

```mermaid
flowchart LR
    A["Airflow pipelines"] -->|"failure report"| B["Backend (FastAPI)"]
    B --> C["Classify: rules, then LLM"]
    C --> D["Ticket and SLA timer"]
    C --> E["LLM root-cause summary"]
    E --> F["Playbook"]
    F -->|"low risk"| G["Re-run pipeline"]
    F -->|"risky or AI-guessed"| H["Wait for human approval"]
    H --> G
    B --> I[("PostgreSQL")]
    B --> J["Slack"]
    B --> K["Dashboard"]
```

## Where this helps in real life

- **The overnight credential expiry.** A nightly load fails at 2 a.m. because a service password expired, and the morning reports show yesterday's numbers. Here, the on-call engineer gets a ticket and a Slack message with the likely cause before the day starts. The rotate-and-re-run step waits for their approval.
- **The cluster that fell over.** A compute cluster restarts in the middle of a job. This is safe to fix automatically, so the system restarts and re-runs, and nobody is woken up.
- **Month-end rate limits.** A heavy reporting day pushes a job over an API quota. The system retries with a delay, and it usually passes.
- **The upstream schema change.** Another team renames a column. Re-running won't help, so the system pauses the pipeline and tells the data owner.
- **Bad data.** A source suddenly sends 40% empty values. The system flags it and holds the batch, so bad data doesn't reach the warehouse.
- **The post-incident review.** "What happened, who approved it, and how long did it take?" is answered by the audit trail, with no one piecing it together from chat history.

## The business case

**The cost today.** Handling a pipeline failure by hand costs engineer time (noticing, investigating, fixing, ticketing, telling people), delays downstream teams that depend on fresh data, and interrupts people outside working hours. Tickets also get written inconsistently, or not at all.

**What this changes.** The routine steps happen in seconds, every incident gets the same ticket and the same notification, and people only spend time on decisions that need judgment.

**Estimating the saving.** The saving depends on the team, so here is a simple way to work it out:

> monthly saving ≈ incidents per month × minutes saved per incident × cost per engineer-minute

The "minutes saved" part should include investigation and paperwork, not only the fix.

**What it costs to run.** The tools are free and open source (Airflow, FastAPI, PostgreSQL, Docker, Slack's free tier). The only usage-based cost is the LLM call for each incident, which is small with a low-cost model. It runs on a laptop or one small server.

**How I'd roll it out.** Start with approval required for every action, so people can see what the system would do. Once they trust it, allow the safest fixes to run on their own.

## Results

| What I measured | Result | Based on |
|---|---|---|
| Classifying failures correctly | 62% with rules alone, 92% with the LLM fallback | 24 realistic error messages kept separate from the ones used to write the rules |
| Time to handle an incident (recover, ticket, notify) | 10.5 seconds automatically, 71 seconds by hand (median) | 3 timed manual rounds |
| Pipeline re-runs that recovered | 15 of 15 | 15 automated recoveries |
| Incidents fixed with no human | 11 of 15 | The rest were risky fixes that waited for approval, as designed |
| Tickets | 14 of 14 resolved, overdue ones escalated | 14 tickets |

## Safety

- If the AI had to guess the failure type, the fix never runs automatically. A person approves it.
- Approving, rejecting and admin actions need an API key. Failure reports need a shared secret. The server refuses these requests if the secrets aren't set.
- Every action is written to an audit trail with who did it and when.

## What's in the repo

- `airflow/dags/` contains the simulated pipelines that fail on purpose
- `backend/app/` contains the classifier, LLM analysis, playbooks, tickets, notifications, security and the API
- `backend/evaluation/` contains the test messages and scripts behind the results above
- `backend/tests/` contains the automated tests, which run on every push with GitHub Actions

## Built with

Python, FastAPI, Apache Airflow, PostgreSQL, Docker, the OpenAI API, Slack and GitHub Actions.
EOF
git add README.md
git status --short
