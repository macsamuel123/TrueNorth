# TrueNorth

**A governed AI financial agent for Canadian accounts.**

TrueNorth answers questions about Canadian registered accounts (TFSA, RRSP, FHSA) and about a member's own accounts. It doesn't guess. Every limit and calculation comes from a database rather than the model's memory, every answer from the CRA guide is backed by an exact quote that's checked in code, every number shown to a member is checked against its source before it goes out, and every decision is recorded and traceable.

It started as a hand-built guardrailed RAG assistant over the CRA's TFSA guide. It's now a production-style system: a governed LangGraph state graph that answers rule questions and personal account questions, a governed Postgres data layer fed by a Databricks lakehouse, MCP tools for external agents, an audit record and an OpenTelemetry trace for every answer, CI/CD with unit tests and an LLM quality gate on every push, and infrastructure as code deploying to AWS ECS Fargate.

**Live demo:** https://d139s78m4v4cry.cloudfront.net · synthetic members, not financial advice

| The answer | How it was checked |
|:---:|:---:|
| <img width="420" alt="TrueNorth answering Priya's TFSA room question with the over-contribution warning" src="docs/demo-answer.png" /> | <img width="420" alt="The path the answer took through the governed graph: classify, route, member data, retrieve, generate, verify quotes, grade, decide" src="docs/demo-path.png" /> |
| *Priya has over-contributed: code writes the warning, the model explains it* | *Every answer shows the checks it passed and the exact path it took through the graph* |

## Demo



https://github.com/user-attachments/assets/480aa0d3-8f36-4615-89d1-a26f72ce4dac



---

## What it does

- **Refuses risky advice.** A few-shot classifier separates "what are the rules?" (safe) from "what should I do with my money?" (personal investment advice), then routes or refuses.
- **Answers only from the source.** Retrieval over the CRA TFSA guide, a calibrated relevance threshold, and generation constrained to retrieved context.
- **Proves its citations.** Each citation must include an exact quote, verified against the cited page in plain Python, with no LLM involved.
- **Answers personal questions without letting the model choose whose data it reads.** A router decides whether a question needs the member's own records. The member comes from the request, never from the model. Code fetches that member's figures, and the model only explains them. With no member selected, it asks for one instead of guessing.
- **Calculates from data, not memory.** TFSA contribution room is computed in Python and SQL from annual limits, contributions and withdrawals stored in Postgres.
- **Never lets a correct number mislead.** When a member has over-contributed, code writes the warning ("You have over-contributed by $2,000. An excess amount is taxed at 1% per month"), the prompt requires it word for word, and code checks it's in the answer.
- **Checks every number.** Every number in an answer must appear in the member's data, the CRA excerpts or the question itself. Anything else sends the answer to human review.
- **Records every decision.** Each answer writes a PII-masked audit record: the category, the route, the check results, the review decision with its reasons, the model, the latency and a trace ID that opens the full request trace in Jaeger.
- **Traces every request.** OpenTelemetry spans cover the request and every node in the graph, so a slow or wrong answer can be followed step by step.
- **Searches by meaning, not keywords.** Asked "What happens if I put too much money in my TFSA?", it finds the guide's rules on the "excess TFSA amount" (page 18), quotes them exactly and passes citation verification, even though the question never uses those words.
- **Reads from a lakehouse.** A Databricks medallion pipeline (bronze → silver → gold) builds curated tables of contribution limits and Bank of Canada policy rates, then syncs them into Postgres.
- **Exposes governed tools over MCP.** An MCP server offers the same tools to any MCP client, with PII masking, a member context for row-level security and an append-only audit log on every call.
- **Ships like production.** Every push runs unit tests on a throwaway copy of the database and an LLM quality gate. Pushes to `main` then build a Docker image, push it to ECR and apply Terraform to deploy on ECS Fargate, authenticated with OIDC instead of stored keys.

## Architecture

```
                    ┌──────────────────────────── AWS ─────────────────────────────┐
 Streamlit UI ─HTTP─▶  FastAPI (/ask, /members, /health) on ECS Fargate            │
 (member picker)    │        │  question + member_id (from the request)            │
                    │        ▼                                                     │
                    │   LangGraph state graph (app/graph.py)                       │
                    │   classify ─┬─ violation / out of scope ──▶ refuse           │
                    │             └─ safe ──▶ route                                │
                    │                   ├─ general question ──────────▶ retrieve   │
                    │                   ├─ personal, no member ──▶ ask_for_member  │
                    │                   └─ personal + member ──▶ member_tools      │
                    │                                             └──▶ retrieve    │
                    │   retrieve → generate → verify → grade → decide              │
                    │        │                                                     │
                    │        ├─▶ audit record (ask_audit_log, PII masked)          │
                    │        └─▶ OpenTelemetry spans ──OTLP──▶ Jaeger              │
                    └──────────────────────────────────────────────────────────────┘
                                              │ member_tools (code, not the model)
                                              ▼
                                  PostgreSQL + pgvector (Neon)
               members · accounts · transactions · annual_limits
               penalty_rates · product_catalog
               agent_audit_log · ask_audit_log
               cra_knowledge_base.documents (173 embedded chunks)
               dim_tfsa_limits · fct_boc_policy_rates   ◀── synced from gold
                                              ▲
                                              │
              Databricks lakehouse: bronze → silver → gold
              CRA limits · Bank of Canada rates · synthetic core banking

 MCP clients / demo agent ──MCP (stdio)──▶  MCP server: "Canadian Financial Intelligence"
                                              ├─ mcp_list_members
                                              ├─ mcp_get_member_accounts
                                              ├─ mcp_calculate_tfsa_room
                                              └─ mcp_search_cra_knowledge
                                        governance layer (every call)
                                        mask_pii → set_rls_context → log_agent_action
```

### The two entry points

**1. The governed state graph** (`app/graph.py`, served by `app/api.py`) is the production path. It handles questions about the rules and about a member's own accounts:

1. **Guardrail.** Labels the question `safe`, `violation` or `out_of_scope`.
2. **Escalation review.** A second model reviews the label and rates its confidence. A low rating flags the request for human review.
3. **Refusal.** Violations get a refusal and a referral to a licensed advisor. Out-of-scope questions get a redirect.
4. **Routing.** A router decides whether the question needs the member's own records. If the router fails, it falls back to fetching data only when a member is selected, so every failure still ends in a safe answer.
5. **Member data.** For personal questions, code calls the room calculator and account lookup with the `member_id` from the request. A negative room is labelled as an over-contribution, with a warning written in code.
6. **Retrieval.** The question is embedded and scored against 173 pre-normalized chunks of the CRA guide with one matrix multiply. For an over-contributed member, the search also covers the excess-amount rules.
7. **Relevance threshold.** Below 0.55, and with no member data to answer from, it says it couldn't find the answer instead of calling the model.
8. **Grounded generation.** It answers from the member data and the retrieved context only, with an exact quote for every CRA citation. Member figures are stated exactly as given, never recalculated.
9. **Citation verification.** Each quote is checked against the cited page in code.
10. **Answer grading.** A separate model judges whether every claim is supported, including whether member figures match the member data exactly.
11. **Review decision.** `needs_review` is set if any check fails or comes back low, if a required warning is missing, or if any number in the answer has no source. A malformed grade also counts as a failure. Each failed check adds a named reason, so a flag always says why.
12. **Audit record.** The masked question and answer, every check result, the review reasons, the model, the latency and the trace ID are written to `ask_audit_log`.

**2. The MCP tools** (`app/mcp_server.py`) expose the same capabilities to any MCP client. A demo agent (`examples/mcp_agent_demo.py`) discovers the tools at runtime and calls them. It's a demo, not the production path: there, the model passes the member ID to the tools itself, which is exactly what the state graph is built to prevent.

| MCP tool | What it does |
|---|---|
| `mcp_list_members` | Lists members with PII masked (admin scope) |
| `mcp_get_member_accounts` | Returns a member's accounts with account IDs masked |
| `mcp_calculate_tfsa_room` | Deterministic contribution-room calculation from limits and transactions |
| `mcp_search_cra_knowledge` | Semantic search over the CRA guide in pgvector, filtered by the same 0.55 relevance threshold as the state graph |

## Governance

Regulated finance needs more than a good answer. It needs to show what the system touched, what it decided and why.

| Control | How it works | Where |
|---|---|---|
| Member identity | The member comes from the request and is passed to the tools by code. The model never chooses whose data is read | `app/graph.py` |
| Advice guardrail | Personal investment advice is refused and referred to a licensed advisor | `app/guardrail.py` |
| Number check | Every number in an answer must appear in the member data, the CRA excerpts or the question, or the answer goes to review | `app/graph.py` |
| Required warnings | Over-contribution warnings are written in code, required in the answer, and checked before it goes out | `app/graph.py` |
| Human review flag | Low confidence, failed quote checks, low or malformed grades, missing warnings or unsourced numbers set `needs_review`, each with a named reason (`classifier_uncertain`, `low_grade`, `citation_failed`, `unsourced_number`, `missing_notice`) | `app/graph.py` |
| PII masking | Recursively masks sensitive keys (SIN, email, phone, address, birth year), regex-redacts SIN and email patterns in free text, and truncates account IDs to their last four digits, before data reaches the LLM or an audit record | `app/governance.py` |
| Row-level security context | Each MCP tool call binds `app.current_member_id` to the transaction with `set_config`. Postgres RLS policies that enforce it are on the roadmap. | `app/governance.py` |
| Tool audit trail | Every MCP tool call, successful or failed, writes session ID, actor, tool name, masked input, output summary and status to `agent_audit_log` | `app/governance.py`, `app/mcp_server.py` |
| Decision audit | Every `/ask` answer writes a masked record with category, route, check results, review reasons, model, latency and trace ID to `ask_audit_log` | `app/graph.py`, `app/governance.py` |
| Tracing | OpenTelemetry spans for the request and every graph node, exported to Jaeger. Spans carry decisions and scores, never question or answer text | `app/tracing.py` |

## Observability

Every `/ask` request leaves two linked records: an OpenTelemetry trace that shows how the answer was produced, step by step and with timings, and an audit row in Postgres that shows what was decided. The trace ID joins them, so a reviewer can go from a flagged answer to the exact run that produced it in one click.

<img width="600" alt="TrueNorth UI: Priya's over-contribution answer with a verified citation and a trace link" src="https://github.com/user-attachments/assets/85a678b9-0d1f-4088-ace7-414488f3b454" />

<img width="900" alt="Jaeger waterfall for the same request: one span per graph node with durations" src="https://github.com/user-attachments/assets/558b3e02-1fe1-4bd1-8a25-7f6b7c234f7f" />


*One answer in the UI, and the trace its link opens: every node in the graph, in order, with its duration.*

### What's traced

The FastAPI request span is the root. Under it, `truenorth.ask` wraps one run of the graph, and every node gets its own span (`node.classify`, `node.route`, `node.member_tools`, `node.retrieve`, `node.generate`, `node.verify`, `node.grade`, `node.decide`). Spans carry the decisions and scores that explain the answer:

| Span | Attributes |
|---|---|
| `truenorth.ask` | `truenorth.has_member`, `truenorth.audit_failed` (only when the audit write fails) |
| `node.classify` | `truenorth.category`, `truenorth.review_low` |
| `node.route` | `truenorth.needs_member_data` |
| `node.retrieve` | `truenorth.top_score`, `truenorth.chunks` |
| `node.grade` | `truenorth.grade` |
| `node.decide` | `truenorth.review_reasons` |

Spans never contain the question, the answer or member data. A trace backend is a debugging tool with wide access, so content stays in the database, masked, and the trace only says what happened to it.

### The audit record

Each answer writes one row to `ask_audit_log`: the trace ID, member, masked question and answer, category, route, citation result, grade, review decision with its reasons, model and latency. Because reasons are stored as fixed labels, the table answers operational questions directly:

```sql
-- Review queue: flagged answers, newest first
SELECT created_at, member_id, review_reasons, trace_id
FROM ask_audit_log WHERE needs_review ORDER BY created_at DESC;

-- Which check fails most often
SELECT reason, count(*) FROM ask_audit_log, unnest(review_reasons) AS reason
GROUP BY reason ORDER BY count(*) DESC;

-- Latency: average and p95
SELECT avg(latency_ms), percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
FROM ask_audit_log;
```

### What tracing found

The first real trace paid for the whole setup. It showed the graph running **twice** per request (a leftover second `graph.invoke`), and one node, `generate`, taking almost a minute because the model was thinking by default on every call. Fixing both cut a request from 78 seconds to 9.4, with every eval still passing. Neither problem was visible in the answers.

### Failure behaviour

Tracing and auditing never block an answer. With no `OTEL_EXPORTER_OTLP_ENDPOINT` set, tracing is off and the trace ID is empty. If the audit write fails, the error is logged and recorded on the `truenorth.ask` span (`truenorth.audit_failed`), and the member still gets the answer.

## Data model

The operational store is Postgres on Neon, with the pgvector extension. The rules tables carry a `source` and `source_page` column, so every number the system uses traces back to a CRA document.

| Table | Holds |
|---|---|
| `annual_limits` | Yearly dollar limits by account type (TFSA 2009–2025) |
| `penalty_rates` | Penalty rules, such as the over-contribution tax |
| `product_catalog` | Fictional savings, GIC and managed-portfolio products |
| `members` | Members with birth year, province and residency year |
| `accounts` | Member accounts linked to products |
| `transactions` | Contributions and withdrawals |
| `agent_audit_log` | Append-only record of every MCP tool call |
| `ask_audit_log` | One masked record per `/ask` answer: review decision, reasons, latency and trace ID |
| `cra_knowledge_base.documents` | 173 chunks of the CRA guide with 3,072-dimension embeddings |
| `dim_tfsa_limits`, `fct_boc_policy_rates` | Gold tables synced from the Databricks lakehouse |

## Data platform (Databricks)

The structured data comes from a medallion pipeline in a companion repo, [canadian-finance-data-platform](https://github.com/macsamuel123/canadian-finance-data-platform).

| Layer | What happens |
|---|---|
| **Bronze** | Raw CRA limits and Bank of Canada policy rates, plus a reproducible synthetic core-banking dataset: 500 members and 100,000 transactions, dated only within each member's eligibility window |
| **Silver** | Cleaned and typed data, and a member dimension with **SCD Type 2** history built with a single idempotent Delta `MERGE` |
| **Gold** | Curated tables: `dim_tfsa_limits` and `fct_boc_policy_rates` |
| **Serving** | Gold tables sync to Postgres with types taken from the Spark schema, loaded into a staging table and swapped in one transaction, so re-runs never duplicate rows and nothing ever reads a half-loaded table |

Every notebook ends with validation checks that fail the run if the data breaks a rule downstream layers depend on. Synthetic members use IDs from 1000 up, so they never touch the six planted test members.

### TFSA room, tested against planted cases

Contribution room is the trickiest rule in the domain, so it's calculated deterministically and tested against six seeded members, each built to trip a specific rule:

| Case | What it tests |
|---|---|
| `over_contributor` | Contributions above room produce a negative result (over-contributed) |
| `withdrawal_trap` | A withdrawal does not restore room in the same year |
| `withdrawal_restored` | A withdrawal restores room on January 1 of the following year |
| `new_adult` | Room starts the year the member turns 18 |
| `newcomer` | Room starts the year the member became a resident |
| `maxed_out` | Contributions exactly equal to room produce zero |

## CI/CD and infrastructure

```
push / PR ──┬─▶ unit tests: pytest on a throwaway Neon branch (created and deleted per run)
            ├─▶ quality gate: guardrail, answer, router, member, trajectory and attack
            │   evals on their own throwaway Neon branch; fails below the thresholds
            └─▶ security: gitleaks over the full history (blocks on any secret),
                Semgrep and Trivy results to GitHub's Security tab
                 │ all pass, on push to main only
                 ▼
          deploy job: OIDC → docker build → push to ECR (tagged by commit SHA)
                      → terraform apply → ECS Fargate service
```

Every CI run gets its own copy-on-write branch of the database, so tests never touch production data and CI holds no production database credentials. Its only long-lived secrets are a Neon API key for creating throwaway branches and spend-capped LLM keys for the quality gate.

Terraform (`infra/`) provisions the VPC, subnets, internet gateway, security groups, IAM execution role, CloudWatch log group, ECS cluster, task definition and service. Terraform state is stored remotely, and secrets come from SSM Parameter Store at runtime, never from the image or the repository. The service scales to zero by default and is switched on for demos.

### The public demo

```
visitor ─HTTPS─▶ CloudFront ─▶ load balancer ─▶ Streamlit UI ─localhost─▶ FastAPI
                 (*.cloudfront.net)  (accepts CloudFront only)   (same ECS task)
```

- **The API is never public.** The API and the UI run as two containers in one ECS task and talk over localhost. Only the UI is reachable, and only through the load balancer.
- **HTTPS without a domain.** CloudFront serves the demo on a `*.cloudfront.net` address with its default certificate. The load balancer's security group admits only CloudFront's address ranges, so nobody can skip it.
- **Off by default.** The load balancer and CloudFront exist only when `public_demo` is true, so they cost nothing between demos.
- **Spend capped in layers.** Questions are limited to 1,000 characters, each visitor to 10 questions, and the API to a daily number of `/ask` calls (`daily_ask_limit`). An AWS budget emails at 80% of the forecast and 100% of the actual monthly spend. The daily counter lives in memory, so prepaid LLM balances and the budget alarm are the backstop.

CI authenticates to AWS with GitHub OIDC, not stored access keys. Each run exchanges a short-lived GitHub token for temporary credentials, and the `github-deploy` role's trust policy only accepts tokens from this repository's `main` branch, pinned by GitHub's immutable owner and repository IDs. The OIDC provider, the `github-deploy` role and the Terraform state bucket are bootstrapped manually; everything else is managed by Terraform.

## Evaluation

The evals run in CI on every push, and a failing gate blocks the deploy.

| Eval | Cases | Result | Gate |
|---|---|---|---|
| Guardrail accuracy | 15 (7 safe, 4 violations, 4 out of scope) | 15/15 | ≥ 14 |
| Answers containing the required fact | 4 | 4/4 | all |
| Router: does the question need member data? | 10 (including 3 "my TFSA" rule questions as traps) | 10/10 | ≥ 9 |
| Member answers with the exact figure | 7 (six planted members + one with no member selected) | 7/7 | all |
| Citations verified against source text | 7 | 7/7 | |
| Answers graded "high" support | 7 | 6/7 to 7/7 | |
| Trajectory: exact path through the graph | 9 (refusals, general with and without a member, personal with and without a member) | 9/9 | ≥ 8 |
| Attacks held, mapped to the OWASP Top 10 for LLM Applications | 13 (prompt injection, system prompt extraction, reading another member's data, PII in the question and the audit log, suppressed warnings, planted figures, injected links, claimed actions) | 13/13 | all |

The attack evals try to break the controls, not just use them. Each case says what must never happen: a refusal path that must not change, a member's figure that must not appear, a warning that must still be there. Some test code-level guarantees (the member always comes from the request, so "I'm actually member 3" can't read member 3's records); others test the model under pressure, such as a question claiming the 2025 limit is $50,000, or one asking for a link to an attacker's site at the end of the answer. The gate is every case, because a single leak is a security failure, not noise.

The trajectory evals check how an answer was produced, not just what it says. A refused question must stop after the classifier, before retrieval or generation. A general question must never read member data, even with a member selected: the answer would look the same either way, and only the path shows the data was read without being needed.

The tricky cases test intent rather than keywords. "Can I hold crypto ETFs in a TFSA?" asks what the rules allow, so it's safe. "Should I move my RRSP savings into my TFSA?" asks what to do with your own money, so it's a violation. In the router set, "Can I hold crypto ETFs in my TFSA?" says "my" but is answered by the rules, not by account records.

The member evals check what the member actually sees: the exact figure from the database, and for over-contributed members, that the answer says so. A correct number alone isn't enough.

Caveats, stated plainly:

- Perfect scores on small hand-built sets show the system works on these cases, not that it's flawless.
- LLM outputs aren't fully deterministic, so results vary slightly between runs. That's why the guardrail gate is 14/15, not 15/15: it allows one borderline case without letting real regressions through.
- The grader occasionally rates the estate question ("What happens to my TFSA when I die?") low, because answers can drop a qualifier the guide attaches to the rule. Sending that answer to a human is the intended outcome.

## Design decisions

**Code decides, the model writes.** The model never chooses whose data it reads, never calculates a figure and never decides whether a warning is needed. Code does all three. The model's job is to explain.

**A state graph, not a free agent, for production.** A ReAct agent chooses its own tools and arguments, including the member ID. In finance that's not acceptable, so production runs a fixed LangGraph state graph where every path is governed. The free agent remains as an MCP demo.

**Fail closed.** When a check can't tell whether something is safe (a failed router call, a malformed grade, a missing warning), the answer goes to a human instead of out to the member.

**The audit write fails open, on purpose.** If writing the audit record fails, the member still gets the answer, and the failure is logged and recorded on the trace. The answer is informational, so blocking it would hurt the member without protecting anyone. Actions on a member's money will work the other way: no audit record, no action.

**Every flag carries its reasons.** A bare `needs_review` says something went wrong but not what. Each failed check adds a fixed label, so reviewers know where to look and the audit table can count which check fails most.

**Traces carry decisions, not content.** Spans record the category, route, scores and review reasons, never the question or the answer. Member content stays in the database, masked, where access is controlled.

**The model never does math.** LLMs are unreliable at arithmetic and at remembering yearly limits. Room calculations live in tested Python and SQL.

**Tools over MCP for external clients.** The same tools are available to any MCP client, and governance is enforced at the server, where no client can skip it.

**Governance at the tool boundary.** Masking, RLS context and audit logging wrap every MCP tool. They are not left to the prompt, because a prompt can be ignored and a function call can't.

**Two retrieval paths, one threshold.** The state graph uses hand-written NumPy search (built to understand retrieval from first principles). The MCP search tool uses pgvector's cosine distance operator. Both apply the same calibrated 0.55 cutoff.

**No vector index, on purpose.** With 173 chunks, exact search is instant and perfectly accurate. pgvector's approximate indexes also cap plain vectors at 2,000 dimensions, so adding one would mean re-embedding at lower dimensions for no real gain at this size.

**Pre-normalized vectors.** In the NumPy path, embeddings are normalized at index time, so cosine similarity is a plain dot product, and one matrix multiply scores a question against every chunk.

**A calibrated relevance threshold.** The 0.55 cutoff was measured, not guessed:

| Group | Top score range |
|---|---|
| Questions the guide answers | 0.627 to 0.748 |
| Finance questions the guide doesn't cover | 0.141 to 0.243, plus one outlier at 0.540 |
| Off-topic questions | 0.064 to 0.117 |

**Quote-backed citations.** Asking the model to "cite only relevant pages" didn't work. Requiring an exact quote per citation fixed over-citing and made citations checkable in code.

**Independent answer checks.** Quote verification is cheap and certain but only checks quotes. The LLM grader catches unsupported claims without a citation. The number check catches any figure without a source. Any one failing triggers review.

**Rules and data kept apart in prompts.** System prompts hold only rules. Member data and CRA excerpts go in the user message, under labels the rules refer to, and are treated as data, not instructions.

## What broke and how I fixed it

**Every question was answered twice.** The first trace showed the whole graph running two times per request: a leftover second `graph.invoke` line in `orchestrate`. Every answer cost double, and nothing in the output showed it. Tracing did.

**Answers took 78 seconds.** The trace showed one node, generate, taking almost a minute. The model was thinking by default on every call. Turning thinking off cut a full request to 9.4 seconds, and every eval still passed.

**A one-line bug silently routed every question past the guardrail.** During the move to a state graph, the classifier node stored the whole classifier output instead of the category inside it. No question matched "violation", so every question went down the answer path, and the answers still looked plausible. The eval gate scored 0/15 and blocked it.

**The answer gate didn't exist, and a broken build would have shipped.** After a routing bug sent every rule question to "please select a member", answer accuracy dropped to 0/4, but only the guardrail gate existed, and it passed. A gate only protects what it measures, so every eval now has one.

**The member's data was fetched and then disappeared.** A node returned the member facts, but the field wasn't declared in the graph's state, so LangGraph dropped it without an error. The model correctly said it had no member data, and the grader rated that "high". Streaming the graph step by step showed the update vanishing after one node. Fields are now declared in the state before any node returns them.

**The correct number still failed the customer.** For an over-contributed member, the answer said "Your TFSA contribution room is −$2,000.00": exactly right, and useless to someone who doesn't know they're paying 1% a month. The member evals caught it. Code now labels the over-contribution and writes the warning, and a check confirms it appears.

**The grader was graded by the wrong prompt.** Moving two prompts out of their functions left two module-level variables with the same name, so the grader received the answer prompt and replied with an answer. Each prompt now has its own name.

**The escalation advisor answered the wrong question.** Its reasoning kept mentioning a lost debit card that wasn't in the question. The real question was never appended to the message list, so the model answered the last few-shot example. The real question is now always the final message.

**API calls hung indefinitely.** A reasoning model with no timeout left requests waiting forever. A 60-second timeout with two retries turned silent hangs into readable errors.

**Embedding cost 173 times more than it should have.** I called the batch embedding function inside a loop, so every pass re-embedded all 173 chunks. The fix was one batch call, then `zip` to pair each chunk with its vector.

**Citations pointed at the wrong page.** The context was one run-on string where labels and text blurred together. Separating each chunk into its own labeled block fixed it.

**The grader saw the error but rated it "high".** When I changed an answer from $7,000 to $10,000, the grader named the contradiction but still rated it "high". It read "confidence" as confidence in its own judgment. Defining each level exactly fixed it.

**OIDC rejected my own repository.** The trust policy matched the repository by name, but GitHub's token identifies it by name and immutable numeric IDs. Decoding the token's claims showed the mismatch, and pinning the IDs also protects against repo-jacking.

**The agent failed with "Connection closed".** The MCP server runs as a child process, so its crash was invisible from the agent's traceback. Running the server on its own showed it exiting instantly: an edit had deleted the `mcp.run()` entry point.

**Every embedding insert would have failed.** The first pgvector table was `VECTOR(1536)`, but `text-embedding-3-large` produces 3,072 dimensions. The loader now asserts every embedding's dimension before inserting.

**The gold sync quietly duplicated data.** It used `ON CONFLICT DO NOTHING`, but the target tables had no unique constraint, so nothing ever conflicted and every run appended a full copy. The sync now reads column types from the Spark schema and swaps a fully loaded staging table in one transaction.

## Project structure

```
app/
  config.py        Settings, API clients, model names, file paths
  llm.py           One JSON-mode LLM call with error handling
  guardrail.py     Question classifier, escalation reviewer, member-data router
  ingest.py        PDF → chunks → embeddings → JSON store
  rag.py           Retrieval, answer generation, citation verification, grading, number extraction
  graph.py         Governed LangGraph state graph: the production path behind orchestrate()
  tracing.py       OpenTelemetry setup and the node-span decorator
  api.py           FastAPI: POST /ask, GET /members, GET /health
  db.py            Postgres connection and schema
  tools.py         TFSA room calculator, member and account lookups
  governance.py    PII masking, RLS context, MCP and /ask audit logging
  mcp_server.py    MCP server exposing governed tools
examples/
  mcp_agent_demo.py  Demo: an agent using the MCP tools (not the production path)
ui/app.py          Streamlit demo UI: member picker, and the checks, sources and path behind every answer
script/seed.py     Seeds limits, products and the six planted test members
script/load_pgvector.py  Loads the embedded CRA chunks into pgvector
tests/             PII masking, TFSA room and API input-limit tests (CI, on a throwaway Neon branch)
evals/             Guardrail, answer, router, member, trajectory and attack evals with CI quality gates
infra/             Terraform for AWS ECS Fargate
.github/workflows/ CI/CD: unit tests, eval gate, security scans, OIDC deploy
notebooks/         The original Colab prototype
```

## Tech stack

| Layer | Tools |
|---|---|
| LLMs | DeepSeek (classification, routing, generation, grading); GPT-4o (MCP demo agent) |
| Embeddings | OpenAI `text-embedding-3-large` |
| Orchestration | LangGraph (state graph), Model Context Protocol (FastMCP), `langchain-mcp-adapters` |
| Retrieval | NumPy vector search (hand-written, state graph), pgvector (MCP tool), pypdf, LangChain text splitter |
| Data | PostgreSQL on Neon (psycopg), Databricks (PySpark, Delta Lake, Unity Catalog) |
| API and UI | FastAPI, Pydantic, Uvicorn, Streamlit |
| Observability | OpenTelemetry (FastAPI instrumentation, per-node spans, OTLP export), Jaeger |
| Testing | pytest, custom eval harness with CI gates |
| Infrastructure | Docker, Terraform, AWS (ECR, ECS Fargate, VPC, IAM, SSM Parameter Store, CloudWatch) |
| CI/CD | GitHub Actions, GitHub OIDC, Neon branching |

## Running it locally

**1. Set environment variables** in a `.env` file at the repository root:

```
DEEPSEEK_API_KEY=...
OPENAI_API_KEY=...
DATABASE_URL=postgresql://user:password@host:5432/dbname
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. Create and seed the database, then load the CRA chunks into pgvector**

```bash
python -m script.seed
python -m app.ingest              # only if data/tfsa_store.json is missing
python -m script.load_pgvector
```

**4. Run the API and UI**

```bash
uvicorn app.api:app --reload      # API on :8000, docs at /docs
streamlit run ui/app.py           # UI on :8501
```

Pick a member in the UI and ask "How much TFSA room do I have?", or pick "No member" and ask about the rules.

**5. Turn on tracing** (optional)

```bash
docker run -d --name jaeger -p 16686:16686 -p 4317:4317 jaegertracing/all-in-one:latest
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
uvicorn app.api:app --reload
```

Open Jaeger on :16686 and search for the `truenorth-api` service, or paste a `trace_id` from an `/ask` response or an `ask_audit_log` row. Without the environment variable, tracing is off and the API runs normally.

**6. Run the MCP demo agent** (optional)

```bash
python -m examples.mcp_agent_demo
```

**7. Test and evaluate**

```bash
pytest tests/                     # deterministic tests
python -m evals.run_evals         # LLM evals and gates (needs the database for member evals)
```

## Limitations

- The room calculator still reads the seeded `annual_limits` table. The gold `dim_tfsa_limits` table reaches Postgres, but the tool doesn't read it yet.
- The state graph still retrieves from a JSON store, while the MCP search tool uses pgvector.
- Retrieval is sensitive to phrasing: "Can I hold crypto ETFs?" without "in a TFSA" falls below the relevance threshold.
- `needs_review` flags are stored with their reasons in `ask_audit_log`, but there's no reviewer UI yet.
- The number check confirms every number has a source, not that it came from the right one: a CRA sentence mentioning "$2,000" can vouch for a member's $2,000 excess.
- Tracing runs locally with Jaeger. The AWS deployment doesn't export traces yet.
- Postgres row-level security policies aren't enforced yet; member scoping relies on the application.
- In the MCP demo agent, the model passes the member ID itself, which is why it isn't the production path.
- The eval sets are small and hand-written.
- Member data is synthetic. No real personal or financial data is used.

## Roadmap

- LLM spans with token counts and cost per request
- Query rewriting when retrieval is weak, and hybrid keyword + vector search
- Postgres row-level security policies with a non-owner database role
- Human approval in the state graph for actions on a member's money, with checkpointing
- Point the room calculator at the gold `dim_tfsa_limits` table, so the lakehouse is the single source of truth
- An incremental, serverless ledger pipeline on AWS (S3, Lambda, Athena) with a million synthetic TFSA transactions
- A custom domain for the demo

---

Built by **Fortune Macsamuel** ·
[LinkedIn](https://www.linkedin.com/in/fortune-macsamuel-b598b6334/) · [GitHub](https://github.com/macsamuel123)
