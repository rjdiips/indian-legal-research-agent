# PRD-004 — Indian Legal Research Agent

| Field | Value |
|---|---|
| **Status** | Draft; data gate passed on 2026-11-06. The owner has committed to publishing the MCP server (§7) |
| **Version** | 0.8 |
| **Date** | 2026-12-09 |
| **Owner** | Rajdeep Sen |
| **Type** | Learning and portfolio build on open judgment data |

## Ground rules

These rules apply to the whole project, so this document can be read on its own.

| Rule | Detail |
|---|---|
| Cost | Zero cash spend. Own hardware and electricity are excluded. No paid decision-model APIs, paid data APIs, proxies, or hosted observability and workflow plans. |
| Data | Public, scraped or synthetic data only. No manual data creation beyond the small audits named in this document. No real personal data is uploaded to any free inference service. |
| Hardware | Either the 4090 machine or the mobile 4060 8 GB machine, never both in one run. `RUNTIME_PROFILE` selects the profile and `LLM_BASE_URL` sets the endpoint. LLM calls go through LiteLLM, so application code doesn't change between profiles. |
| Public repo | Don't commit internal hosts, API keys or redistributable copies of scraped sources unless their licence allows it. |

**Shared 4090.** The model is served by vLLM, and another team's workload has priority on it.
1. Never start, stop or restart the model server, and never start LM Studio on this machine.
2. Only request the served model ID. Check `GET /v1/models` before each run, and stop if the model isn't listed.
3. Use at most 2 parallel calls, and run large batches overnight.
4. Keep prompts to about 32K tokens, and aim for 8-16K per request. Keep the server address in local config.

**OpenRouter (laptop profile).** The free tier is reported as 50 requests a day and 20 a minute; confirm the live limit with `GET /api/v1/key`. The 1,000-a-day tier needs 10 purchased credits, which breaks the zero-cost rule. Send public data only, because retention terms are unconfirmed. Don't switch models in the middle of an evaluation run, and record the exact model used for every response.

**Engineering standards.**
- **Response cache:** Key each LLM and decision-model response by a hash of model, prompt or questions, and input. The loaded LLM runs without a fixed seed, so replay means reading stored outputs, not recomputing them.
- **Testing:** Run unit tests and CI against recorded responses. Run live model evaluations only as deliberate, budgeted jobs.
- **Probabilities:** Treat all model probabilities as uncalibrated until they've been checked on this project's own labelled data. Set decision thresholds on an earlier or development set, then report results on a separate set.
- **Stack:** Python 3.12 and `uv`, FastAPI, LangGraph with a Postgres checkpointer, official MCP SDK, Postgres 17 with `pgvector`, `tsvector` and `pg_trgm`, `bge-m3`, `bge-reranker-v2-m3`, Docling (with Tesseract OCR) and PyMuPDF, self-hosted Langfuse, pytest, Docker Compose.

**Typed decision model.** A typed decision model answers typed questions about a given state in one pass, and returns probabilities instead of generated text. Typed models suit choices that can be resolved from the evidence provided. Trained classifiers suit forecasts and numeric scoring with real outcome labels. Published comparisons report that typed models are [weaker on knowledge and reasoning, and overconfident](https://alphasignal.ai/news/artificial-analysis-decision-index-shows-jev-beats-claude-haiku-5-5-at-11x-speed).

| Item | Rule |
|---|---|
| Question types | `noul` (yes/no), `choice` (one of a fixed set), and `score` where the model supports it |
| Batching | Send all questions about one state in one request where the model supports it; otherwise send them one at a time behind the same port |
| Model choice | **Not chosen yet.** Candidates include `pplx-decider-flash`, JevK5 and Kev. All need checking before use |
| Cost rule | The chosen model must run locally on open weights. Hosted Jev and paid `pplx-decider` calls break the zero-cost rule |
| Role of the LLM | Extraction of hard fields, agent reasoning, and memo or report writing. It doesn't set scores or probabilities |
| Precedence | Deterministic rule, then the project's typed model or classifier, then human review |

The application calls the model through one port, so the choice can change without touching application code. The first milestone that uses it must confirm the chosen model's question types, batching support, probability output, memory use and latency.

```python
class DecisionModel(Protocol):
    def decide(self, state: dict, questions: dict[str, Question]) -> dict[str, Answer]: ...

class Decision(BaseModel):
    decision_id: UUID
    question_id: str
    choice: str
    source: Literal["rule", "decision_model", "classifier", "human"]
    question_type: Literal["noul", "choice", "score"] | None
    probabilities: dict[str, float] | None      # model output only
    model: str | None
    model_version: str | None
    input_hash: str
    evidence_ids: list[str]
    latency_ms: int
    created_at: datetime
```

## 1. Summary

The agent answers Indian legal research questions from Supreme Court judgments, cites specific passages, and warns when a cited judgment may no longer be good law. It abstains when evidence is weak.

Finding a relevant judgment isn't enough, because a reranker can surface a passage that has since been overruled. This project combines retrieval with a citation graph and a typed decision model to address that.

The paid Indian Kanoon API is replaced by free [AWS Open Data judgment sets](https://registry.opendata.aws/indian-supreme-court-judgments/). The project works without hand-labelled relevance data, because judgments' own citations supply test cases.

The Supreme Court judgments MCP server is also published as a public, installable package listed in the official MCP registry, so anyone can use it from their own MCP client. Searches found no MCP server for Indian legal data, so it fills a real gap.

The agents work in parallel: one researcher per legal issue and one citation checker per authority, compared against a sequential agent on multi-issue questions built from real citations.

Optional work that is not part of the build is listed in [§15](#15-optional-not-part-of-the-build).

## 2. Goals and non-goals

| ID | Goal | Measure |
|---|---|---|
| G1 | Retrieve cited precedents | Reported recall@50, nDCG@10 and MRR on masked citations, with a reranking gain |
| G2 | Avoid future law | 100% of retrieved judgments predate the query's `as_of_date` |
| G3 | Flag overruled law | Precision ≥ 90% for "overruled" on a reviewed sample, with recall reported. The basic pattern starts at 54% |
| G4 | Ground answers | 100% of quoted passages match the stored text exactly. For OCR judgments that means the OCR text, not the page image |
| G5 | Abstain sensibly | Answer quality rises as coverage falls on the abstention curve |
| G6 | Stay free | Zero cash cost on either machine |
| G7 | Publish the MCP server | Package on PyPI, listed in the official MCP registry. A new user can install it with one command and run a search on a CPU-only machine |
| G8 | Research in parallel | Per-issue and per-authority fan-out reported against the sequential agent on multi-issue questions: gold-set recall, citation validity, calls, tokens, latency |
| G9 | Measure parsing quality | Text quality, citation extraction, citation resolution and retrieval recall reported for the existing text against Docling parses, including a fresh OCR of every page, on the same sample |
| G10 | Report run costs | p50 and p95 latency and cost per question from Langfuse traces, in the agent evaluation and the README |

**Non-goals:** legal advice; replacing a lawyer or commercial citator; all 15.9M High Court PDFs; regional-language retrieval in the MVP; live case status; a public legal-advice product; a hosted server; any paid hosting.

## 3. Use cases

- **UC-1, research:** "What test applies to anticipatory bail where X?" returns a cited answer, with related authorities.
- **UC-2, validity check:** Given a judgment, show later cases that follow, distinguish or overrule it, with the sentences that say so.
- **UC-3, historical view:** Answer as of a date, so a case overruled later appears as good law at that time.
- **UC-4, abstention:** If evidence conflicts or retrieval is weak, ask for clarification or decline, explaining why.

## 4. Data

### Sources

| Need | Source | Notes |
|---|---|---|
| Supreme Court judgments | [AWS Open Data](https://registry.opendata.aws/indian-supreme-court-judgments/), [repo](https://github.com/vanga/indian-supreme-court-judgments) | Measured: 38,392 unique English judgments from 1950 to 2026, with English tars totalling 22.69 GB. CC-BY-4.0, Parquet metadata, no AWS account needed. Covers SCR-reported judgments only |
| Statutes | [Annotated Central Acts](https://zenodo.org/records/5088102) | Working source: 858 acts, up to 2020 |

Credit the data source to meet CC-BY-4.0. Read each dataset's current licence before release. The data gate couldn't determine whether the maintainers can license everything scraped from `scr.sci.gov.in`, so check this, with legal advice if needed, before any public release.

### Loader rules

- Deduplicate on `path`, since 5,181 metadata rows are repeats.
- Use `decision_date` for all date logic, because the S3 `year` is the reporter year.
- Record the snapshot used, because the bucket updates about twice a month.

### Data gate result

The gate passed on 2026-11-06 using 200 judgments stratified by decade. The [full report](data-gates/REPORT.md) has the method and limits.

| Check | Threshold | Measured | Result |
|---|---|---|---|
| Usable text | ≥ 80% | 100% (lower bound 98.2%) | Pass |
| Citation extraction | ≥ 70% | 90.3% (85.8–94.3) | Pass |
| Citation resolution | ≥ 50% | 61.4% (54.7–67.6); string match alone 28.8% | Pass |
| Treatment language | Projected ≥ 300 sentences | 7,375 (1,097–18,611) | Pass |
| Metadata | ≥ 90% | 99.83% across all 38,392 judgments | Pass |

**What the pass doesn't show:**
- **Treatment volume is overstated:** 42 of 78 candidates came from one judgment. A steadier figure is about 1,705 judgments (669–2,987) with a true sentence.
- **Linking is the hard part:** Only 6 of 45 true sentences contained a parseable citation.
- **Older citations resolve poorly:** Resolution runs from 15% in the 1950s to 75% in the 2020s.
- **Text isn't clean:** About 80% of the corpus is OCR over scans. Hand checks were done by the agent, not a lawyer.

**For any rerun:** Replace the treatment check with distinct overruled decisions that resolve to a corpus judgment. Report citation resolution by decade, and keep foreign and High Court citations as their own category.

### Scope

Start with English Supreme Court judgments, scaling from recent years backward as storage and time permit.

## 5. Automatically generated labels

### Retrieval: citation masking

1. Find a citation in a judgment.
2. Remove the citation and case name from the surrounding passage.
3. Use that passage as a query, restricted to judgments before the citing date.
4. Treat the cited judgment as relevant.

This yields thousands of test cases. It's a proxy: uncited cases can also be relevant, so absolute scores are pessimistic. It's best for comparing retrieval configurations.

Metadata holds only SCR and INSC citations, so build an SCC and AIR to SCR crosswalk by mining parallel citation chains across the corpus. Foreign and High Court citations resolved at about 3%, so give them their own category.

### Treatment: pattern-based labels

Extract sentences that mention a resolved citation near treatment language.

| Label | Example signals |
|---|---|
| `overruled` | "overruled", "no longer good law" |
| `followed` | "followed", "relied upon", "affirmed" |
| `distinguished` | "distinguished", "not applicable on facts" |
| `doubted` | "doubted", "referred to a larger Bench" |
| `neutral` | Citation with no treatment signal |

Patterns must exclude negated uses such as "not overruled", references to a third case, and overruled objections and pleas. In the gate, the basic pattern was only 54% precise. A simple filter reached 69% with no true sentence lost, but it was tuned on those same 78 sentences, so that isn't an independent result.

These labels test the decision model; they don't train it. To check that it isn't just spotting keywords, also test it on sentences with the signal words hidden.

**Linking sentences to cases:** Add short-name and `(supra)` resolution, scoped to cases cited earlier in the same judgment. Without it, most treatment sentences can't be linked to a case.

**Headnote labels:** Evaluate editorial labels as a separate signal, such as suffixes like "– overruled" and `Case Law Reference` tables. Sampled judgments with such a heading rose from 5 of 25 in the 2000s to 19 of 25 in the 2020s. Most say "relied on" or "referred to", so they help `followed` and `neutral` more than `overruled`. This came from a post-hoc observation, so test it before relying on it.

**Manual audit:** Review about 100 "overruled" predictions and 100 sentences from other classes. This is the only hand labelling, and it's required to state precision.

The research for this PRD found no published Indian dataset labelling negative treatment, so a documented silver-label set could be an original contribution. IL-PCR isn't assumed as a second test set: its parent dataset is gated with a non-commercial licence, and access hasn't been checked.

## 6. Decision models

A typed decision model handles choices that can be resolved from the text, as explained in the [ground rules](#ground-rules). A small trained classifier makes the final answer-or-abstain call, because it combines numeric signals and typed-model probabilities may be overconfident.

| Decision | Method | Input | Output |
|---|---|---|---|
| Citation treatment | Decision model, `choice` | Sentence, citation context | `followed`, `distinguished`, `doubted`, `overruled`, `neutral` |
| Passage relevance | Decision model, `noul`, batched | Question, reranked passages | Relevant or not |
| Current validity | Rules over the graph and treatment decisions | Later treatment events, bench sizes if available | `good`, `caution`, `overruled`, `unknown` |
| Retrieval sufficiency | Decision model, `choice` | Question, evidence | `sufficient`, `retrieve_more`, `clarify` |
| Claim support | Decision model, `noul` per claim | Claim, cited passage | Supported or not |
| Answer or abstain | Calibrated logistic regression | Reranker scores, source agreement, validity flags, sufficiency probability | `answer`, `abstain` |

Train the answer-or-abstain model on earlier cases where a known cited authority was or wasn't found, and test it on later ones. Its limits must be stated, because this is a proxy for answer quality.

The LLM carries out agent reasoning and writes answers, but these models handle the decisions.

`unknown` is the required result when evidence is missing. Never present the absence of a negative citation as proof that a case is good law.

## 7. Architecture

```text
download -> parse -> extract citations -> resolve citations -> build graph
                                    \-> treatment decisions -> test against silver labels
                    \-> chunk -> embed -> index

question -> supervisor -> Send per issue: [researcher -> retrieval and reranking] x N -> join
         -> Send per authority: [citation checker] x M -> join
         -> sceptic -> sufficiency (loop back at most twice) -> writer -> verifier -> answer or abstain
```

### LangGraph agents

| Agent | Job | Tools |
|---|---|---|
| Supervisor | Plans sub-questions and limits budget | State only |
| Researcher | Finds passages and statutes | `search_judgments`, `get_statute_section` |
| Citation checker | Traces the graph and validity | `get_citations`, `get_treatment` |
| Sceptic | Looks for contrary authority and larger-bench decisions | `search_judgments`, `get_citations` |
| Writer | Writes only from approved evidence | State only |
| Verifier | Checks quotes and citations against stored text | `get_judgment` |

The sceptic has a real job: searching for contrary authority rather than rephrasing the researcher's output. Limit retrieval retries to two.

The agents first run in sequence, which is the baseline. The MVP then adds the parallel research below and compares the two.

### Parallel research

Two parts of the chain are naturally independent:

- **Issues.** Legal questions often raise several separate issues, such as limitation, jurisdiction and the merits. One researcher covering all of them gets a crowded context.
- **Authorities.** Each candidate judgment's later treatment and validity can be checked without looking at the others.

| Change | How |
|---|---|
| Researcher per issue | The supervisor splits the question into issues and caps them at 4. LangGraph `Send` starts one researcher per issue. A reducer merges evidence and removes duplicate passages. |
| Citation checker per authority | Fan out over the candidate judgments after the researcher join. Each worker traces later treatment and validity in the graph. |
| Retrieval channels | Inside `search_judgments`, run dense, BM25, exact citation and graph expansion concurrently. This is plain async code, not agent parallelism. |
| Unchanged | The sceptic stays after the join, because it needs the researchers' candidates to look for contrary and larger-bench decisions. Claim-support checks stay batched as typed-model questions. |

**Limits:**
- **Speed:** The shared 4090 allows at most 2 parallel LLM calls, and OpenRouter allows 20 requests a minute and 50 a day. In the `gpu4090` profile the reranker runs on CPU, so branches compete for it. The gain is in structure and context size, not latency.
- **Budget:** Give each worker a token and call budget. The supervisor caps N issues and M authorities, so a vague question can't fan out into many calls.
- **Checkpoints:** Each worker writes to its own keyed slot in the merged state. A resume after an interrupt must not rerun finished branches.
- **Default:** If parallelism doesn't improve recall or cost, say so and keep the sequential agent as the default.

### Non-naive RAG

1. **Cleaning and structured parsing:** Remove page heads, margin letters and the judgment's own citation first. Then separate headnote if present, facts, arguments, reasoning and order where feasible. Keep paragraph numbers for pinpoint citations.
2. **Hybrid retrieval:** Combine dense search, BM25 and exact matching for citation strings and statute sections.
3. **Graph expansion:** Add closely linked authorities and later treatment events.
4. **Reranking:** Rerank up to 50 candidates with `bge-reranker-v2-m3`, and limit passages per judgment for diversity.
5. **Corrective loop:** Grade evidence, rewrite weak queries, then abstain.

### Graph tables

```sql
CREATE TABLE judgments (
  judgment_id TEXT PRIMARY KEY,
  title TEXT,
  decision_date DATE,
  court TEXT,
  bench_size INT,
  source_uri TEXT NOT NULL,
  text_quality TEXT NOT NULL -- ocr | born_digital
);

CREATE TABLE citations (
  citation_id UUID PRIMARY KEY,
  citing_id TEXT NOT NULL REFERENCES judgments,
  cited_id TEXT REFERENCES judgments, -- null if unresolved
  raw_citation TEXT NOT NULL,
  resolution_method TEXT, -- string | name | parallel | crosswalk | short_name | supra
  paragraph INT,
  context TEXT NOT NULL
);

CREATE TABLE treatments (
  citation_id UUID NOT NULL REFERENCES citations,
  label TEXT NOT NULL,
  source TEXT NOT NULL, -- pattern | decision_model | human
  probability NUMERIC,
  model_version TEXT
);
```

### MCP servers

| Server | Tools |
|---|---|
| `judgment-corpus` | `search_judgments(query, court, as_of_date)`, `get_judgment`, `get_passage` |
| `citation-graph` | `get_citations(id, direction, as_of_date)`, `get_treatment(id, as_of_date)` |
| `statutes` | `get_statute_section(act, section, as_of_date)` |

All tools are read-only and enforce `as_of_date`. This replaces the [existing Indian Kanoon MCP server](https://pypi.org/project/indian-kanoon-mcp/), and it teaches more than wrapping an API.

### Published MCP server

The owner will publish the Supreme Court judgments server. The project's own agents use the published package, so there's one codebase rather than an internal copy and a public fork.

| Item | Decision |
|---|---|
| Scope | `judgment-corpus` and `citation-graph`, combined into one server. `statutes` stays internal until its source licence is checked |
| Name | Working name `indian-sc-judgments-mcp`. Check that it is free on PyPI and in the registry before release |
| Distribution | PyPI package, run with `uvx`. Listed in the [official MCP registry](https://registry.modelcontextprotocol.io/) under a GitHub-verified namespace (`io.github.<owner>/…`), published with the free `mcp-publisher` CLI and a `server.json` |
| Transport | `stdio` by default; Streamable HTTP for anyone who wants to host it themselves |
| Spec | Current MCP spec at release, using the official Python SDK. Every tool marked read-only through tool annotations |
| Data | The package ships no judgments. On first run, `init` downloads the metadata Parquet and selected years from the public AWS bucket, which needs no account, then builds the index in the user's own Postgres 17 with pgvector, run with Docker. The user chooses year ranges to control disk use |
| Citation graph | Built locally by the same deterministic extractor. Treatment labels in the package come from patterns only, and are marked `source: pattern`. Typed-model labels stay internal unless the derived data is cleared for release |
| Attribution | Every result includes the original source URI and a CC-BY-4.0 credit line for the dataset |

**Public tools:**

| Tool | Purpose |
|---|---|
| `search_judgments(query, as_of_date, year_from, year_to, limit)` | Hybrid or BM25 search with pinpoint paragraphs |
| `get_judgment(id)` | Metadata, text quality and source link |
| `get_passage(id, paragraph)` | Exact paragraph text for quoting |
| `lookup_citation(citation)` | Resolve a citation string such as an SCR, SCC or AIR reference, or a case name, to a judgment, with the resolution method |
| `get_citations(id, direction, as_of_date)` | Cases this judgment cites, or cases that cite it |
| `get_treatment(id, as_of_date)` | Later treatment events with supporting sentences, label source and confidence. Returns `unknown` when nothing is found, never "good law" |

Also expose each judgment as an MCP resource (`sc-judgment://{id}`), so clients can attach one to a conversation.

**Release checklist:**
- README with install steps and config snippets for Claude Desktop, Claude Code and Cursor.
- Disclaimer that this is not legal advice, and that treatment labels are machine-generated.
- Contract tests for every tool, plus a manual pass with the MCP Inspector.
- Semantic versioning and a changelog. The index format is versioned, so upgrades rebuild or migrate it.
- The licensing position from §4 is checked before any derived data, such as a prebuilt index or citation graph, is published. Code-only release doesn't depend on it.

### Scraping

All data comes as a bulk download, so the build doesn't scrape. Don't scrape Indian Kanoon, which is [reported to sit behind Cloudflare](https://scrape.do/industries/ai-llm/indiankanoon-scraper/) and may have terms against it.

## 8. Runtime

| Job | `gpu4090` | `laptop4060` |
|---|---|---|
| Parse and citation extraction | CPU | CPU |
| Embedding | CPU; possibly over several nights | GPU; faster |
| Reranking | CPU, as a batch | GPU |
| OCR (fresh OCR of scanned pages, if §10 shows a gain) | CPU, Tesseract through Docling; measure pages a second on the sample first | GPU, one job at a time; a vision model only when enough GPU memory is free |
| Typed decision model | CPU; measure latency, then size batch runs | GPU, sharing memory with retrieval; no OpenRouter quota used |
| Answer-or-abstain classifier | CPU | CPU |
| Agent evaluation | Overnight on the shared model | About 5–10 questions a day on OpenRouter |

Retrieval and treatment evaluations use no LLM, so they can run across thousands of cases on either machine, subject to measured decision-model latency. Keep agent evaluation to about 50–100 questions.

Set the embedding plan from the measured corpus: 38,392 judgments and 22.69 GB of English tars. Use quantised vectors if storage or memory is tight.

Parse `bench_size` from the PDF, since only 12.7% of `judge` metadata values contain more than one name.

## 9. API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/research` | Start a research run |
| `GET` | `/v1/research/{id}` | Answer, evidence or abstention |
| `GET` | `/v1/judgments/{id}` | Judgment and passages |
| `GET` | `/v1/judgments/{id}/treatment?as_of=` | Validity and supporting sentences |
| `GET` | `/v1/search?q=&as_of=` | Direct retrieval, without agents |

## 10. Evaluation

### Retrieval comparison

| Configuration | Metrics |
|---|---|
| BM25 | recall@50, nDCG@10, MRR |
| Dense | Same |
| Hybrid | Same |
| Hybrid plus reranker | Same, with latency |
| Plus graph expansion | Same |

Report results by decade, or limit the headline result to 1990 onward and disclose that, because citation resolution is weak in earlier decades. No public comparison on Indian case law was found, so a published comparison would be useful.

### Parsing comparison

About 80% of the corpus is OCR over scans. Their text is the publisher's OCR layer, which is poor in the older decades ("Si11g", "Enginee1ing", "t!ie"). By default Docling keeps a PDF's text layer and runs OCR only on image areas with no text, so a default Docling parse does not test better OCR. Measure how much a better parse helps, instead of assuming it.

1. Take a sample of about 200 judgments, stratified by decade and by `text_quality`, with most of them scans.
2. Parse each one in these ways, alongside the existing text:
   - Docling with the PDF's text layer (layout only);
   - Docling with a fresh OCR of every page (`force_full_page_ocr`, Tesseract, CPU);
   - optionally, a Docling vision model (GraniteDocling), only when enough GPU memory is free.
3. Report, for each version: a text-quality measure (the share of words not in an English and legal word list), citation extraction rate, citation resolution rate, and recall@50 on masked citations from those judgments.
4. Report the parse time per page and the projected time for all scanned judgments, and decide from these numbers whether to re-parse or re-OCR the whole corpus or only a slice.

If a re-parse doesn't help, say so and keep the existing text. If a fresh OCR helps, it becomes a pipeline step before cleaning, and chunking, masking and embedding run again on the new text. Quote checks (G4) then use the new text.

(Changed in 0.8, 2026-12-09: fresh OCR added. 0.7 compared only a default Docling parse.)

### Treatment

- Per-class precision, recall and confusion matrix.
- Distinct overruled decisions that resolve to a corpus judgment, not only sentence counts.
- Results for headnote labels, reported separately.
- Results on the audited sample, separate from pattern labels.
- Results on sentences without the obvious signal words.

### Agent

- **Test questions:** Convert masked citation contexts into research questions with an LLM, and record that they're generated.
- **Metrics:** Known authority found, citation validity, overruled-case warning rate, abstention curve, calls and tokens per question, and p50 and p95 latency and cost per question from Langfuse traces. Cost on local hardware is reported in tokens and GPU seconds.
- **Baseline:** One prompt over hybrid retrieval, without agents or the graph. A [related paper](https://arxiv.org/abs/2602.23371) reports 70% vs 37.5% for hybrid RAG and knowledge graph vs RAG alone, on only 40 synthetic questions, so test this comparison at larger scale.

### Sequential against parallel

The masked-citation questions above have one issue each, so they don't exercise the fan-out. Build multi-issue questions from real citations, without hand labelling:

1. Take a judgment that cites several authorities in different paragraphs.
2. Mask every citation, and combine 2–4 of those passages into one question.
3. Treat the set of judgments actually cited as the gold answer.

| Configuration | Metrics |
|---|---|
| Sequential agent | Recall of the gold set, citation validity, calls, tokens, p50 and p95 latency |
| Per-issue researchers | Same |
| Per-issue researchers plus per-authority checkers | Same |

Report results on single-issue questions too, to show the fan-out doesn't hurt them.

### Regression check in CI

Keep a small fixed retrieval set (about 200 masked citations over a fixed corpus slice, committed as fixtures). CI runs BM25 and hybrid retrieval on it and fails if recall@50 drops more than 2 points below the stored baseline. Update the baseline only in a commit that says why.

**Deliverables:** data gate report, retrieval comparison, parsing comparison, silver-label documentation, treatment audit, abstention curve, sequential against parallel comparison, latency and cost figures, and sample answers with evidence.

## 11. Testing

| Layer | Test |
|---|---|
| Unit | Citation parser, name normalisation, negation rules |
| Golden | Hand-checked judgments with expected citations and paragraphs |
| Date logic | Property test: no result postdates `as_of_date` |
| Masking | Query text doesn't contain the masked case name or citation |
| Verifier | Altered quotes are rejected |
| Graph | Retry and budget limits; abstain path |
| Replay | Stored responses reproduce an answer |
| Integration | `testcontainers` for Postgres; recorded LLM responses |
| Fan-out | Issue and authority caps hold; empty fan-out goes straight to the sufficiency check |
| Reducer | Merged evidence has no duplicate passages and keeps each issue's source |
| Checkpoint | Resuming after an interrupt doesn't rerun finished branches |
| Budget | A worker that runs out of budget returns partial evidence and is marked as incomplete |
| Retrieval regression | CI fails if recall@50 on the fixed set drops more than 2 points below the baseline |

## 12. Milestones

| Day | Deliverable |
|---|---|
| 1 | Repo, snapshot record, corpus downloader and deduplicating loader |
| 2 | Metadata, text cleaning, parser and `bench_size` extraction |
| 3 | Citation extraction, resolution, crosswalk, and short-name and `(supra)` handling |
| 4 | Citation graph and treatment patterns |
| 5 | Masked retrieval evaluation set |
| 6 | Chunking, embedding, BM25 and dense search |
| 7 | Hybrid search, reranking, retrieval report |
| 8 | Parsing comparison: Docling parses of the sample (text layer, fresh OCR), with text-quality, extraction, resolution and recall results |
| 9 | Decision-model port confirmed, treatment decisions and audit |
| 10 | MCP servers with date enforcement |
| 11–12 | Sequential LangGraph agents, verifier and validity flags; Langfuse tracing on every call |
| 13 | Multi-issue evaluation set from real citations |
| 14 | Per-issue researcher fan-out with reducer and caps |
| 15 | Per-authority citation checker fan-out; checkpoint and budget tests |
| 16 | Answer-or-abstain classifier; agent evaluation, sequential against parallel, with latency and cost |
| 17 | API and simple research UI |
| 18 | Retrieval regression check in CI; README, results and limits |
| 19 | Package the MCP server: `init` command, contract tests, README and client snippets |
| 20 | Publish to PyPI and the MCP registry; test a fresh install on a clean machine |

**Done when:** a reviewer can ask a question as of a date, inspect pinpoint citations and validity warnings, see an abstention case, and read the retrieval, parsing and treatment reports and the sequential against parallel comparison, with latency and cost per question. They can also install the published MCP server with one command, and search judgments from their own client.

## 13. Risks

| Risk | Mitigation |
|---|---|
| About 80% of the corpus is OCR over scans | Cleaning stage; `text_quality` field; OCR-aware quote checks; narrower time range if needed |
| Citation formats vary widely | Parser fixtures; crosswalk; resolution rate reported by method and decade |
| Noisy treatment labels | Negation and objection filters, audit, `unknown` state, and counting distinct decisions |
| Treatment sentences can't be linked to a case | Short-name and `(supra)` resolution; report the linked share |
| Public release of scraped court data | Check the dataset's licensing position first |
| Decision model only spots keywords | Masked-signal testing and separate evaluation |
| Good-law warnings give false comfort | Explicit `unknown`; no claim of citator coverage |
| Overruling depends on context | Show supporting sentences; treat partial overruling carefully; recommend checking the source |
| Corpus too large for hardware | Scale by year; quantise vectors; defer High Courts |
| Personal details in judgments | Query original public data only; don't publish derived personal profiles; exclude sensitive cases from demos |
| Output treated as legal advice | Prominent notice; evidence-first UI; abstention |
| Published server users trust pattern-only treatment labels | Label source and confidence on every result; `unknown` instead of "good law"; disclaimer in the README and tool descriptions |
| First-run download too large for users | Year-range selection in `init` |
| Fan-out doesn't improve recall or cost | Report it; keep the sequential agent as the default |
| Docling or fresh OCR too slow on CPU for the whole corpus | Measure on the sample first; re-OCR only the low-quality slice (oldest decades first), use the GPU when free, or keep the existing text |
| Published package goes unmaintained | Pin dependencies; index format version; state the support level in the README |

## 14. Open questions

1. How reliably can bench size be parsed from the PDFs?
2. Can a prebuilt index or citation graph be published, so users skip the local build? This depends on the licensing check in §4.

## 15. Optional (not part of the build)

Nothing in this section is in the goals, milestones or done criteria above. Each item needs its own decision before work starts.

### Hosted demo

A small public demo, so a reviewer can try the project without installing anything. Build it only if the licence check in §4 clears hosting derived data, such as the index and citation graph. If it doesn't, ship the screen recording only.

| Item | Decision |
|---|---|
| What it shows | Search, a judgment's citations, and treatment events with their supporting sentences, using the published MCP server's tools behind a simple UI |
| What it leaves out | The agents and any generated answer, so there is no LLM cost and nothing reads as legal advice |
| Search | Keyword search in Postgres only, with no embedding or reranker models, on a free CPU tier |
| Corpus | A limited year range, such as 2000 onward, sized to the free tier's disk and memory |
| Limits | Per-visitor rate limit; no accounts; no logging of queries beyond counts |
| Notices | Not legal advice; treatment labels are machine-generated; CC-BY-4.0 credit on every page |
| Fallback | A short screen recording in the README, for when the demo is down |

| Item | Detail |
|---|---|
| Test | Rate limit holds; no endpoint calls an LLM |
| Risk: hosting derived court data isn't cleared | Don't build the demo; ship the screen recording only |
| Risk: free tier too small or changes its terms | Limit the year range; keep the screen recording |

### Second reranker comparison

Compare at least one more reranker with `bge-reranker-v2-m3` in the retrieval comparison, if time permits.

### Extra sources

| Source | Notes |
|---|---|
| [Nyaykosh](https://negd.gov.in/our_projects/nyaykosh-law-as-code/) statutes | Responds without a login, but lists only four instruments, so it's a narrow addition. API not tested. Open question: does its coverage grow enough to matter? |
| [`bharat-courts`](https://pypi.org/project/bharat-courts/) loader | Not used for the Supreme Court corpus. Revisit as an adapter if a High Court is added, because it handles the High Court bucket layout |
| [High Court judgments](https://registry.opendata.aws/indian-high-court-judgments/) | CC-BY-4.0; reported about 15.9M PDFs, so one court at most, and only after the main evaluation. Open question: should it enter the evaluation, or only serve as a scale test? |

### Small collector

A small polite collector for one public source of new judgments or statute changes, only if the source's terms permit it.
