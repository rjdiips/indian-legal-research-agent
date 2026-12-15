# Indian Legal Research Agent

An agent that answers Indian legal research questions from Supreme Court judgments. It cites the exact passages it uses. It warns you when a cited judgment may no longer be good law. It abstains when the evidence is weak.

Built from [PRD-004](docs/PRD-004-Indian-Legal-Research-Agent.md). Terms are defined in [GLOSSARY.md](GLOSSARY.md). Design decisions are in [docs/adr/](docs/adr/).

## The problem

A search engine can find a relevant judgment. It cannot tell you if a later judgment overruled it. A lawyer who cites an overruled case loses the argument.

This project joins three parts to solve that:

- **Retrieval** finds passages that answer the question.
- **A citation graph** records which judgment cites which, and how. The graph is a set of links between judgments, stored in Postgres.
- **A typed decision model** makes each yes/no or pick-one choice from the text, such as "does this sentence overrule the cited case?". A typed decision model is a model that must return one value from a fixed list, not free text.

The language model (LLM) writes the answer. The decision models and rules make the decisions.

## What it does

| Use case | Example |
|---|---|
| Research | "What test applies to anticipatory bail where X?" gives a cited answer and related authorities. |
| Validity check | For one judgment, show the later cases that follow, distinguish or overrule it, with the sentences that say so. |
| Historical view | Answer as of a date. A case overruled later shows as good law at that date. |
| Abstention | If the evidence conflicts or is weak, ask for clarification or decline, and say why. |

It does not give legal advice. It does not replace a lawyer or a commercial citator.

## Data

- **Judgments:** the free [AWS Open Data Supreme Court set](https://registry.opendata.aws/indian-supreme-court-judgments/). It has 38,392 unique English judgments from 1950 to 2026 (22.69 GB of tars). The licence is CC-BY-4.0. No AWS account is needed.
- **Statutes:** [Annotated Central Acts](https://zenodo.org/records/5088102), 858 acts up to 2020.

About 80% of the judgments are OCR text over scanned pages. OCR (optical character recognition) turns a page image into text. OCR text is readable but can have character errors.

Each download is fixed as a **Snapshot**: a content-hashed list of the files used. The bucket changes about twice a month. Every derived result names the Snapshot it came from.

## How it works

```text
download -> parse -> extract citations -> resolve citations -> build graph
                                    \-> treatment decisions -> test against silver labels
                    \-> chunk -> embed -> index

question -> supervisor -> one researcher per issue (parallel) -> join
         -> one citation checker per authority (parallel) -> join
         -> sceptic -> sufficiency -> writer -> verifier -> answer or abstain
```

1. **Corpus.** Download the tars, extract the text, and clean it. Cleaning removes page heads and margin letters. It splits each judgment into Opinions and numbered Pinpoint paragraphs, so a citation can point to "para 12 of Opinion 2".
2. **Citations.** Find every mention of another case. Link each one to exactly one judgment in the corpus, or leave it unresolved. Short names and "(supra)" mentions are linked only to cases cited earlier in the same judgment.
3. **Treatment.** Label what the citing judgment does with each cited case: `followed`, `distinguished`, `doubted`, `overruled` or `neutral`. A sentence that reports what some other case did gets no label ([ADR-0004](docs/adr/0004-treatment-is-the-citing-judgments-own-act.md)).
4. **Search.** Hybrid search joins BM25 keyword search, dense vector search and exact match on citation strings. A reranker (`bge-reranker-v2-m3`) reorders the top 50 results.
5. **Agents.** LangGraph runs the agents. The supervisor splits the question into at most 4 issues. One researcher per issue finds passages, and the researchers run in parallel. One citation checker per authority traces the graph, and the checkers also run in parallel. A sequential version of the same agents is the baseline for comparison. The sceptic searches for contrary or larger-bench authority. The writer uses only approved evidence. The verifier checks every quote against the stored text.
6. **Decision.** A calibrated logistic regression makes the final answer-or-abstain call from reranker scores, source agreement and validity flags.

Validity is `good`, `caution`, `overruled` or `unknown`. `unknown` is the result when evidence is missing. The absence of a negative citation is never proof of good law.

## Evaluation without hand labels

Judgments cite other judgments, so they supply their own test cases:

1. Find a citation in a judgment.
2. Remove the citation and case name from the passage.
3. Search with that passage, limited to judgments decided before the citing judgment.
4. Count a hit if the cited judgment comes back.

This gives recall@50, nDCG@10 and MRR for each retrieval setup. Pattern-based treatment labels ("silver labels") test the decision model. They do not train it.

The project also measures these:

- **Parsing comparison.** Re-parse about 200 judgments with Docling. Compare citation extraction, citation resolution and recall@50 with the current text.
- **Sequential against parallel.** Compare the two agent versions on questions with 2–4 issues. Build each question from real citations in one judgment.
- **Latency and cost.** Langfuse traces give p50 and p95 latency and cost per question. Langfuse is a tool that records each model call.
- **Regression check in CI.** CI runs retrieval on a small fixed set. The build fails if recall@50 drops more than 2 points below the stored baseline.

## Goals

| Goal | Target |
|---|---|
| No future law | 100% of retrieved judgments predate the query's `as_of_date`. |
| Flag overruled law | Precision ≥ 90% for `overruled`, with recall reported. |
| Grounded answers | 100% of quoted passages match the stored text exactly. |
| Zero cost | Runs free on local hardware. No paid services. |
| Published MCP server | On PyPI and the official MCP registry. One command installs it. It runs on a CPU-only machine. |

## Layout

```text
packages/indian-sc-judgments-mcp/   published MCP server package
  src/indian_sc_judgments_mcp/
    corpus/       download, snapshot, loader, cleaning, parsing
    citations/    extraction, resolution, crosswalk, short names and (supra)
    treatment/    pattern labels
    search/       local store, BM25, dense + reranker
    server.py     MCP tools and resource
    cli.py        init and serve
  tests/
src/legal_agent/                    research system; uses the package above
  llm/            LiteLLM client, 4090 guard
  decisions/      decision-model port, validity, answer-or-abstain
  retrieval/      chunking, embedding, hybrid search, graph expansion
  parsing/        Docling re-parse for the parsing comparison
  agents/         LangGraph state, nodes, sequential and parallel graphs
  mcp_statutes/   internal statutes MCP server
  api/            FastAPI (PRD §9)
  eval/           masking, metrics, retrieval, parsing, agent and regression evaluations
  tracing.py      Langfuse tracing
migrations/       Postgres schema
tests/            unit, golden, integration, fixtures
data/  reports/   local only; not committed
```

## Setup

Needs Docker: Postgres 17 with pgvector is the app's only database and runs in a container ([ADR-0001](docs/adr/0001-postgres-in-docker-single-store.md)). Integration tests also start a throwaway Postgres container.

```bash
cp .env.example .env
uv sync                 # add --extra models for bge-m3, the reranker and Docling (pulls torch)
make db-up              # Postgres 17 + pgvector on :5440
```

## Run the corpus pipeline

```bash
uv run legal-agent migrate        # apply SQL migrations
uv run legal-agent run            # ingest, extract-text, clean-text, then report
```

Each step also runs alone: `ingest`, `extract-text`, `clean-text`, `report`. Run `uv run legal-agent --help` for the options.

## Tests

```bash
make test               # pytest
make lint               # ruff check and format check
```

## Licence and credit

Code: MIT. Judgment data: CC-BY-4.0, from the [indian-supreme-court-judgments](https://github.com/vanga/indian-supreme-court-judgments) project. Check each dataset's current licence before any public release.
