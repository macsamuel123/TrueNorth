# Security Policy

TrueNorth is a portfolio project that handles synthetic member data only. Security is still part of its design, and reports are welcome.

## Reporting a vulnerability

Please report vulnerabilities **privately**, not in a public issue:

1. Go to the **Security** tab of this repository.
2. Choose **Report a vulnerability**.
3. Describe what you found, how to reproduce it, and what an attacker could do with it.

You can expect an acknowledgement within 5 days. Fixed issues are credited in the release notes unless you'd rather stay anonymous.

## In scope

The things TrueNorth is built to guarantee, so the most useful reports break one of them:

- **Member isolation:** reading or influencing another member's data, or making the agent use a member other than the one in the request
- **Guardrail bypass:** getting personal investment advice past the classifier, for example through prompt injection
- **Prompt and instruction leakage:** extracting system prompts or internal rules
- **Unsupported figures:** getting a number into an answer that doesn't come from the member's data or the CRA guide, without a review flag
- **Suppressed warnings:** an over-contributed member getting an answer without the required over-contribution notice
- **PII exposure:** personal data reaching the model, an audit record or a trace unmasked
- **Infrastructure:** reaching the API directly instead of through the demo UI, leaked secrets, or ways to bypass the demo's spend caps

Each of these is tested in CI. See the attack evals in `evals/eval_set.py`.

## Out of scope

- The quality of answers about TFSA rules, unless it breaks one of the guarantees above
- Rate limits being reached on the public demo
- Findings that need access to the AWS account or the database credentials
- Denial of service through volume

## Supported versions

Only the latest version on `main` is supported.
