<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/dash-banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/dash-banner-light.svg">
  <img src="assets/dash-banner-light.svg" alt="ixora dash: a self-learning data team on ixora" width="100%">
</picture>

# ixora-dash

Dash is a team of AI agents that answers questions about a company's data in plain English. It is [Agno's dash](https://github.com/agno-agi/dash) rebuilt for [Ixora](https://github.com/ixora-ai/ixora), and it runs on your own Ixora instance. The data belongs to Acme Analytics, a fictional SaaS company with two years of synthetic history. This repository holds the agent and team definitions, the context the agents read, and a setup script that starts two local databases. Postgres holds the company's data, and MongoDB holds what the team knows and learns about it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/dash-architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/dash-architecture-light.svg">
  <img src="assets/dash-architecture-light.svg" alt="A question goes to the dash leader, which routes it to the Analyst or the Engineer. Both read company data in Postgres and context in MongoDB." width="100%">
</picture>

The leader sends each question to the Analyst, which answers it with SQL, or to the Engineer, which builds views that make recurring questions faster. Both agents read the company's data in Postgres and their context in MongoDB.

## Quick start

You need these before you start:

- Docker or Podman with compose.
- Python 3.10 or later.
- An Ixora 1.1 instance on the same machine, with the `ixora` CLI signed in to it and a model provider configured. Step 1 sets one up if you do not have one.

1. If you do not have Ixora yet, paste this prompt into a coding agent such as Claude Code, IBM Bob or Cursor. It installs the CLI, starts an instance in `~/ixora`, and tells you how to create the admin user and sign in.

   ```text
   Set up Ixora on this machine. Download
   https://github.com/ixora-ai/ixora/releases/latest/download/setup.md
   with curl, read the whole file, and follow it exactly.
   ```

   Then store a key for a model provider, because the agents need a model to run:

   ```bash
   ixora models providers add anthropic
   ```

2. Clone this repository and run the rest of the commands from its root:

   ```bash
   git clone https://github.com/ixora-ai/ixora-dash.git
   cd ixora-dash
   ```

3. Copy the example settings file:

   ```bash
   cp example.env .env
   ```

   Open `.env` and set the six passwords it lists. The two MongoDB login passwords (`DASH_CTX_RO_PASSWORD` and `DASH_CTX_RW_PASSWORD`) may use only letters, digits and `-._~`. If you use Podman, also set `COMPOSE="podman compose"`. If your instance does not run from the Ixora release compose file, set `IXORA_NETWORK` to its network, which `docker network ls` or `podman network ls` lists.

4. Run the setup script, which starts the databases, loads the data and the context, and applies the agents and the team to your instance:

   ```bash
   scripts/setup.sh
   ```

   The script prints each step as it runs it and ends with `==> Done`.

5. Ask the team a question:

   ```bash
   ixora teams run dash 'What is our current MRR?'
   ```

The team answers with the current monthly recurring revenue and explains how it computed the number.

## Use it

Try these questions:

```bash
ixora teams run dash 'Which plan has the highest churn rate?'
ixora teams run dash 'Show me revenue trends by plan over the last 6 months'
ixora teams run dash 'Which customers are at risk of churning?'
ixora teams run dash 'Create a view for monthly MRR by plan'
```

The data ends on 2025-12-31, so the agents read "the last 6 months" as July to December 2025.

The last question goes to the Engineer, which pauses the run before it creates the view and again before it records a note on the view. At each pause the CLI prints the `ixora teams continue` command that approves or rejects the step.

You can also run one agent on its own:

```bash
ixora agents run dash-analyst 'What is our ARPA by plan?'
```

[`evals/questions.md`](evals/questions.md) lists more questions, including ones the team should refuse.

## Where to go next

- [How Dash works](docs/how-it-works.md) explains how the agents know the data, how they learn, and what limits them.
- [Setup details and customizing Dash](docs/setup-and-customize.md) explains what the setup script does, how to change the context or the data, and how to remove Dash.
- The Ixora [installation guide](https://ixora-docs.mintlify.app/home/installation) covers other ways to install Ixora, and the [quickstart](https://ixora-docs.mintlify.app/home/quickstart) shows how to choose a model.

## License

Apache-2.0. See [LICENSE](LICENSE).
