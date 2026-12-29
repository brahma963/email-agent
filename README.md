# AI Customer Support Email Agent

An email agent that answers customer support emails in a Gmail inbox. It reads each new email, picks the relevant part of a knowledge base, and writes a reply grounded only in that knowledge base. When a human should handle the email, it sends a short acknowledgement instead and labels the thread for a colleague.

This repository is set up as a **demo for Muse brain-sensing headbands**. It answers questions about the headbands, setup and troubleshooting, the Muse app and Premium subscription, shipping, returns, and warranty. To use it for your own product, replace the knowledge base and prompt; see [Adapting it to your store](#adapting-it-to-your-store).

> **Unofficial demo.** This project is not affiliated with, endorsed by, or connected to Interaxon Inc. Muse is a trademark of Interaxon Inc. The knowledge base is a summary of Muse's public help pages as of December 2026 (each file lists its sources) and may be out of date or incomplete. Do not use it to answer real Muse customers. Replies are signed "Muse support (demo)".

> **Use a dedicated support mailbox, and set `ALLOWED_SENDERS` for demos.** Without an allowlist, the agent replies to every email in the inbox that doesn't have the `ai-processed` label yet, including old ones the first time it runs.

## How it works

```
Gmail inbox ──► poller ──► guards ──► classifier ──► support agent ──► rules ──► reply or escalate
                (every N s)  (skip bulk,   (cheap model:    (reads the KB     (Python decides
                             auto-replies,  KB section,      via tools,        the next step for
                             own mail)      needs a human?)  drafts a reply)   reported problems)
```

- **The models propose, Python decides.** The classifier and the agent return structured output. [app/ai/decide.py](app/ai/decide.py) and [app/ai/rules.py](app/ai/rules.py) make the final call. The agent escalates when: the email has attachments, an escalation rule applies, the knowledge base doesn't answer the question, the reply would promise a refund, shipment, replacement, date or call, or a reported problem needs an action from staff.
- **Escalation:** the customer gets a short acknowledgement in their language, and the thread gets the `needs-human` label. The agent leaves that thread alone until someone removes the label.
- **State:** Gmail labels (`ai-processed`, `needs-human`) and four Postgres tables: `events` (each Gmail message is handled once, with up to 3 retries), `tickets`, `messages`, and `knowledge_base`.
- **The knowledge base** lives in [knowledge_base/](knowledge_base/) as Markdown. Each file is a section, and each `## ` heading is an entry. A seed script loads it into the database.

## Prerequisites

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- A Gmail (or Google Workspace) mailbox for support
- A Google Cloud project with an OAuth client (set up below)
- A [Supabase](https://supabase.com) project, or any Postgres database
- An [OpenAI API key](https://platform.openai.com/api-keys)
- Docker, optional, for running in a container

## Setup

### 1. Install

```bash
git clone https://github.com/brahma963/email-agent.git
cd email-agent
uv sync
cp .env.example .env
```

### 2. Gmail access

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a project and **enable the Gmail API**.
2. **Google Auth Platform → Branding / Audience:** set up the OAuth consent screen with user type *External*, and add your support mailbox as a **test user**.
3. **Clients → Create client → Desktop app.** Download the JSON and save it as `credentials.json` in the repo root. It is gitignored.
4. Get a refresh token. A browser opens; sign in as the support mailbox:
   ```bash
   uv run python scripts/get_refresh_token.py
   ```
   Copy the three printed `GOOGLE_*` lines into `.env`.

> While the consent screen's publishing status is **Testing**, Google expires refresh tokens after **7 days**. For a long-running agent, set it to **In production**. For your own mailbox you can accept the "unverified app" warning; Google's verification is only needed for apps other people sign in to.

The agent uses the `gmail.modify` scope to read mail, send replies, and add labels.

### 3. Database

1. Create a Supabase project.
2. Create the tables from [supabase/migrations/](supabase/migrations/), using either:
   - the Supabase CLI: `supabase link --project-ref <your-ref>` then `supabase db push`, or
   - the dashboard's **SQL Editor**: paste the migration file and run it.
3. Put the **Session pooler** connection string (**Connect** button, port 5432) in `.env` as `DATABASE_URL`. The direct `db.<ref>.supabase.co` host is IPv6-only and fails from most Docker and cloud networks.
4. Load the knowledge base:
   ```bash
   uv run python -m scripts.seed_knowledge_base
   ```

### 4. OpenAI

Set `OPENAI_API_KEY` in `.env`. `CLASSIFIER_MODEL` and `AGENT_MODEL` take Pydantic AI model names such as `openai:<model>`. The classifier can be a smaller, cheaper model.

### 5. Sender allowlist (recommended for demos)

Set `ALLOWED_SENDERS` to a comma-separated list of addresses and `@domains`, e.g. `ALLOWED_SENDERS=you@example.com,@yourteam.example.com`. Mail from anyone else is skipped (it gets the `ai-processed` label and an `events` row with reason `sender not on allowlist`, and no reply). Leave it empty to answer everyone.

All settings are described in [.env.example](.env.example).

## Running

```bash
uv run python -m app.poller          # the agent: polls Gmail every POLL_INTERVAL_SECONDS
uv run fastapi dev app/main.py       # HTTP app (currently only GET /health)
```

Smoke-test the Gmail connection. **This sends a real reply** to the newest unprocessed email:

```bash
uv run python -m scripts.gmail_check
```

### With Docker

```bash
docker compose up --build            # builds the image, reads .env, runs the poller
docker compose down
```

The image includes neither `.env` nor `credentials.json`; settings are read from the environment when the container starts. Run only **one** poller per mailbox at a time.

### Deploying to AWS (EKS)

To run the agent 24/7 on Amazon EKS, with the image in ECR and settings in Secrets Manager, follow **[docs/deploy-aws.md](docs/deploy-aws.md)**. It costs about $110/month while the cluster exists. In short:

```bash
make ecr push        # image -> ECR
# store your .env values in Secrets Manager as "email-agent/prod"
make cluster         # EKS via eksctl (or build it in the AWS Console)
make eso deploy      # External Secrets Operator, then the agent
make status logs
```

`make help` lists every target. Nothing in the repo is tied to one AWS account: the region and account come from your AWS CLI configuration.

## Evals

[evals/golden_emails.py](evals/golden_emails.py) holds sample emails with the expected knowledge-base section and action (`reply` or `escalate`). The eval runs the real models; it calls OpenAI and reads the knowledge base from the database, but sends no email:

```bash
uv run python -m evals.run_evals
```

Run it after changing prompts, models, the knowledge base, or the rules.

## Adapting it to your store

| What | Where |
|---|---|
| Your facts, policies, tone, and escalation rules | [knowledge_base/](knowledge_base/). One Markdown file per section, `## ` per entry. Keep `brand-and-tone.md` and `escalation-rules.md`; the agent reads both on every email. Re-run the seed script after editing; it also removes entries and sections that are no longer in the files. Text above the first `## ` (the title and the `Sources:` line) is not loaded. |
| Section names | The `Section` type in [app/ai/schemas.py](app/ai/schemas.py) must list your knowledge-base file names, plus `other`. |
| Company name | `COMPANY_NAME` and `COMPANY_DESCRIPTION` in `.env`, plus the sign-off in `knowledge_base/brand-and-tone.md`. |
| Agent instructions | `INSTRUCTIONS` in [app/ai/agent.py](app/ai/agent.py). |
| Product problems and what happens next | `Issue` in [app/ai/schemas.py](app/ai/schemas.py) and the decision tree in [app/ai/rules.py](app/ai/rules.py). Steps in `CUSTOMER_STEPS` get a reply; any other step escalates with a proposed action for your team. |
| Tests | Replace the cases in [evals/golden_emails.py](evals/golden_emails.py) with emails your customers actually send. |

## Development notes

**Code path for one email:** `poller.poll_once` → `pipeline.handle_message` → `pipeline.process` → `ai.decide.decide`.

- **Each message is handled once.** `db.start_event` ([app/db.py](app/db.py)) claims a Gmail message by inserting it into `events`. If the message is already there, it is re-claimed only when its status is `failed`, which increments `attempts`; otherwise it is just labelled `ai-processed`. After 3 failed attempts, it is labelled anyway so it stops retrying. One email failing never stops the poll loop.
- **Gmail labels are state.** The poller looks for `in:inbox -label:ai-processed`. While any message in a thread has `needs-human`, the agent skips the whole thread. Both labels are created automatically on first start.
- **Guards run before any AI call** ([app/guards.py](app/guards.py)): our own and sent mail, `Auto-Submitted` mail, and bulk or list mail are skipped.
- **A reply is always sent:** the drafted answer, or the classifier's acknowledgement on escalation. Then the outbound message and the ticket status (`answered` / `escalated`) are recorded.
- **The agent reads the knowledge base through tools** (`list_sections`, `get_section`). An output validator makes it retry when the reply is empty or mentions AI or the knowledge base.
- **Settings load at import time** ([app/config.py](app/config.py)), so importing almost any `app` module needs a valid `.env`.
- **Keep section names in sync** across the `Section` type in [app/ai/schemas.py](app/ai/schemas.py), the knowledge-base file names, and the eval cases.
- **Guards run before any AI call,** including the `ALLOWED_SENDERS` allowlist (`sender_allowed` in [app/guards.py](app/guards.py)).
- **Evals** score only `section` and `action`. Test emails mimic the output of `format_thread`. To try one case, filter `GOLDEN_EMAILS`, or call `app.ai.decide.decide("Subject: ...\n\nCustomer (a@b.com):\n...")` directly.
- **Deployment files must stay account-neutral.** `deploy/k8s/` and `deploy/eksctl-cluster.yaml` use `__IMAGE__`, `__AWS_REGION__` and `__AWS_ACCOUNT_ID__` placeholders, which the Makefile fills in. Don't add a kustomize `namespace:` field: it would also be stamped onto the cluster-scoped `ClusterSecretStore`. Use `make manifests` to see the rendered output offline.
- **Run exactly one poller per mailbox:** the deployment uses `replicas: 1` and `strategy: Recreate`.

## Project layout

```
app/              poller, pipeline, Gmail client, database access, guards
app/ai/           classifier, support agent, rules, decision logic, schemas
knowledge_base/   Markdown knowledge base (loaded into Postgres)
evals/            golden emails and the eval runner
scripts/          OAuth token helper, knowledge-base seeder, Gmail smoke test
supabase/         database migrations
deploy/           eksctl cluster config and Kubernetes manifests (Kustomize)
docs/             AWS deployment guide
```

## License

[MIT](LICENSE)
