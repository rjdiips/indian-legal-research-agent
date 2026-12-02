# Data gate report: credit memo and legal agent

**Run:** 2026-11-06, 07:05–07:40 UTC. **Audience:** Rajdeep Sen, project owner, deciding which project to build first.

## 1. Recommendation

**Build PRD-004 (Indian legal research agent) first.** It passed all five checks. PRD-003 (credit memo) failed on access: CRISIL's terms explicitly ban scrapers and ban using site content to train machine learning models. I stopped collecting from CRISIL at that point, so its data questions remain unanswered.

The legal pass comes with one condition: the "overruled" feature needs more work than PRD-004 assumes. The basic pattern is only 54% precise, and most true sentences name the overruled case in a form a citation parser can't read.

**Decisions for the owner:**
1. Confirm PRD-004 as the first build.
2. Decide what happens to PRD-003: close it, ask Crisil for written permission, or commission a terms check of ICRA and CARE. This handoff didn't trigger that check, because it applies only when CRISIL fails on downgrade count alone.

## 2. Scorecard

A gate passes only if every check passes. `INCONCLUSIVE` is not a pass.

### Gate 1: credit memo, CRISIL. Result: **FAIL**

| Check | Threshold | Measured | Sample | Result |
|---|---|---|---|---|
| Access and terms | Allowed, or at least not prohibited | Explicitly prohibited | Terms of Use, Disclaimer, `robots.txt` | **FAIL** |
| History | ≥ 3 years for ≥ 200 issuers | Not measured | 0 rationales | INCONCLUSIVE |
| Rating actions | Dated sequence per issuer | Not measured | 0 | INCONCLUSIVE |
| Downgrades | ≥ 100 events | Not measured | 0 | INCONCLUSIVE |
| Structure | ≥ 80% parse into sections | Not measured | 0 | INCONCLUSIVE |
| Financial tables | Parseable in ≥ 60% | Not measured | 0 | INCONCLUSIVE |

### Gate 2: legal agent, Supreme Court dataset. Result: **PASS**

Rates are corpus-weighted by decade, as pre-registered. Intervals are 95% bootstrap by judgment, except usable text (exact binomial).

| Check | Threshold | Measured | Sample | Result |
|---|---|---|---|---|
| Usable text | ≥ 80% | **100%** (lower bound 98.2%) | 200 judgments | **PASS** |
| Citation extraction | ≥ 70% | **90.3%** (85.8–94.3); unweighted 87.4% | 146 of 167 judgments with a detected signal | **PASS** |
| Citation resolution | ≥ 50% | **61.4%** (54.7–67.6); unweighted 55.1% | 1,666 unique citations per judgment | **PASS** |
| Treatment language | Projected ≥ 300 | **7,375** (1,097–18,611) | 78 candidates, 50 hand-checked, 54% precise | **PASS** |
| Metadata | ≥ 90% | **99.83%** (date 100%, name 99.83%) | All 38,392 judgments | **PASS** |

Resolution by method, on the same 1,666 citations:

| Method | Weighted rate | 95% interval |
|---|---|---|
| Citation string alone | 28.8% | 24.8–33.0 |
| Name alone | 38.6% | 33.3–43.6 |
| String or name | 54.6% | 48.9–59.5 |
| String, name or parallel citation (gate value) | 61.4% | 54.7–67.6 |
| Unresolved because the match was ambiguous | 0.5% (7 citations) | not computed |

## 3. Access

### CRISIL: prohibited

[Terms of Use](https://www.crisilratings.com/content/crisilratings/en/home/website-terms-of-use.html), under "Restrictions on Use":

> "You shall not use, attempt to use, or assist anyone to use or attempt to use any robot/bot, spider, scraper, code, or any other tool, algorithm, process or methodology to access, monitor, mirror, index, or use the website or any of its content;"

> "You shall not use, attempt to use, or assist anyone to use or attempt to use any of the information available on the Crisil Ratings website … to develop or train any machine learning models or related technology;"

The terms also bar generative AI and ML tools from accessing or creating derivative works from site content. The [Disclaimer](https://www.crisilratings.com/content/crisilratings/en/home/disclaimer.html) says such copies "will also be in breach of the intellectual property rights of Crisil Ratings" and reserves "the right to take appropriate actions, including legal actions".

- **Downloading by hand wouldn't fix this.** The ML clause covers the information itself, however it's collected, and PRD-003's classifier and LLM feature extraction both use it that way.
- **`robots.txt` doesn't override the terms.** Its `User-agent: *` block doesn't list the rationale paths I tested, and a generic agent is allowed under it. It disallows a list of named bots, including GPTBot and CCBot.
- **My own requests:** I made 5 scripted requests to CRISIL's domains: 2 for `robots.txt`, 1 for the rationale page, 1 for the Terms and 1 for the Disclaimer. The rationale page was fetched in the same batch as `robots.txt`, before I had read the terms. It contained no rationales. I deleted that snapshot and made no listing calls. Only the terms, disclaimer and `robots.txt` copies remain.

**Could not determine:** how far back rationales go, whether a listing or archive exists, whether a rationale contains a multi-year rating history table, the downgrade count, whether Crisil would grant permission, and ICRA's or CARE's terms.

### Supreme Court dataset: permitted

- **Licence:** The [registry page](https://registry.opendata.aws/indian-supreme-court-judgments/) lists CC-BY-4.0 and "Access (No AWS account required)". The [repo README](https://github.com/vanga/indian-supreme-court-judgments) says "free to use, share, and adapt the data as long as you provide appropriate attribution". The root `LICENSE` path returned 404, but GitHub's API reports the repo licence as `cc-by-4.0`.
- **Collection:** The README prefers tar and parquet for bulk access and says individual PDFs are "exposed for targeted access". I took parquet metadata and 240 individual PDFs. The bucket has no `robots.txt` (404).
- **Pacing:** Across the 396 logged S3 requests, the median gap was 3.3 seconds. One gap was 0.55 seconds, when one download process ended and the next began; `run_all.sh` now pauses there. The 2 S3 listing requests made by `s3_list.py` aren't in the fetch log.
- **Could not determine:** whether the dataset's maintainers can license everything scraped from `scr.sci.gov.in`. I collected nothing from that site and didn't read its terms. Check this, and get legal advice if needed, before any public release.

### Side checks (no effect on the gate)

- **Nyaykosh responds without a login.** The [NeGD page](https://negd.gov.in/our_projects/nyaykosh-law-as-code/) and `lawascode.negd.in` both returned 200. I didn't call an API endpoint. The page lists coverage of only the DPDP Act 2023, Online Gaming Rules 2026, Aadhaar Act 2016 and IT Act 2000, with "217+ provisions". It can't serve as a general statute source yet.
- **IL-PCR isn't confirmed as openly available.** Hugging Face returned 401 for `Exploration-Lab/IL-PCR`. The parent `IL-TUR` dataset has `gated: manual` and a `cc-by-nc-sa-4.0` tag, and its README links IL-PCR on OneDrive under a non-commercial licence. I didn't open that link or create an account.

## 4. Method

Definitions, scoring rules and the sample design were written to `results/PREREGISTRATION.md` before any judgment PDF was downloaded. By then I had inspected only the metadata. The parsing rules were built on a separate dev sample, then hashed and frozen before the main sample was parsed. The hashes still match.

- **Population:** 38,392 unique English judgments, from joining all 77 metadata files to the English file indexes. Dates run from 1950-03-14 to 2026-10-06.
- **Sampling:** 25 random judgments per decade from the 1950s to the 2020s (200 total, seed 20261106), by `decision_date`. The dev sample is 40 other judgments (seed 20261107).
- **Usable text:** Uses the PDF's embedded text layer with no OCR. All three are required: mean ≥ 500 characters per page; ≥ 80% of pages with ≥ 100 characters; ≥ 70% of alphabetic tokens in an English dictionary.
- **Citation detection:** Deliberately broad and separate from the parser: reporter tokens near numbers, bracketed year forms, or a case name ("X v. Y") outside the judgment's own title.
- **Citation parsing:** Strict forms for SCR, SCC, AIR, SCALE, JT, INSC, SCC OnLine, ILR and foreign reporters, with repairs for common OCR damage. Page headers and the judgment's own citation are removed from both detection and parsing.
- **Citation resolution, against all metadata:**
  - **String:** exact match on SCR or INSC, the only citation forms the metadata holds. An SCR citation with no volume matches on year and page if that's unique.
  - **Name:** both parties match a title, with a compatible year and a date no later than the citing judgment. More than one match counts as ambiguous, and ambiguous matches don't count as resolved.
  - **Parallel:** a citation chained by `:` or `=` to a citation that resolves by string.
- **Treatment:** A candidate contains "overruled" (including "over-ruled" and "over ruled") or "no longer good law", excluding negated uses, `Para N` table rows and exact repeats within a judgment. A true result states that a specific judgment or decision was overruled. Overruled objections and pleas, generic statements, requests to overrule and conditionals are false.
- **Projection:** Candidate rate per decade × decade population × pooled precision. I pre-registered PASS as the interval's lower bound being ≥ 300, which is stricter than the handoff's wording.

**Changes after the first registration, all made before the main sample was parsed:** excluding table rows and exact repeats, and adding parallel-citation resolution. Without parallel citations the resolution result is 54.6%, which is still above the threshold, but its interval crosses 50%.

**Manual checks.** The Claude agent running this gate read these against the extracted text and metadata; no lawyer reviewed them. Verdicts are in `results/main/handcheck_citation_verdicts.json` and `scripts/handcheck_labels.py`.

| Check | Sample | Result |
|---|---|---|
| Parsed citation is correct | 40 | 36 correct; misses from OCR damage or truncation |
| Name-only match finds the right case | 40 | 40 correct |
| String match finds the right case | 20 | 18 correct |
| Parallel-only match finds the right case | 10 | 10 correct |
| String and name agree | 205 | 200 agree; of the 5, 3 string errors, 1 name error, 1 variant metadata entry |
| "Overruled" candidate is true | 50 random | 27 true (54%) |
| "Overruled" candidate is true, sensitivity | All 78 | 45 true (58%) |
| Detected but not parsed | All 21 | About 11 false signals (judge names, page heads), about 10 real citations |
| Not detected | 6 of 33 | No missed citations, but by keyword window only, not a full read |

Judgment-level extraction is understated by those false signals; I didn't adjust the scored value.

## 5. Limits and bias

**The treatment pass is less solid than 7,375 suggests.**
- **Clustering:** 42 of 78 candidates come from one 2023 judgment about review after overruling, and 13 from one 1982 judgment. The 2020s estimate rests on that single judgment, and the 2000s sample found none.
- **More stable floor:** 10 of 200 judgments contain at least one true sentence, which projects to about **1,705 judgments** (669–2,987). Dropping the top two judgments leaves a projection of about 2,014 sentences. Both clear 300.
- **Sentences aren't events:** 33 of the 45 true sentences come from that one 2023 judgment and mostly restate the same overruling. The 45 sentences cover roughly a dozen overruled decisions or groups of decisions, by my reading. Some are High Court decisions, which aren't in this corpus.
- **Linking to a case is the hard part:** only 6 of 45 true sentences contain a parseable citation, in 4 judgments; that projects to 1,142 (108–2,785), an interval that crosses 300. Allowing "X v. Y" names as well gives 14 sentences and 2,471 (552–5,430). Most rely on short names such as "Pune Municipal Corporation".
- **Recall wasn't measured:** sentences that overrule a case in other words, or that OCR damaged, aren't counted.
- **Judgment calls:** I marked generic and conditional statements false. Marking them true would raise precision and wouldn't change the verdict.

**Citation resolution varies heavily by decade.** Unweighted rates in the sample:

| Decade | 1950s | 1960s | 1970s | 1980s | 1990s | 2000s | 2010s | 2020s |
|---|---|---|---|---|---|---|---|---|
| Resolved | 15% | 37% | 41% | 33% | 64% | 48% | 70% | 75% |
| Citations | 143 | 63 | 66 | 334 | 111 | 124 | 210 | 615 |

- **The pass depends on name matching.** String matching alone reaches only 28.8%, because metadata holds just SCR and INSC citations. SCR resolves at 92%, SCC at 65% and AIR SC at 47%.
- **Some citations can't resolve.** Foreign, High Court and other non-Supreme Court reporters make up 451 of 1,666 citations, and resolved at about 3%. Supreme Court reporters alone resolve at 73.4% weighted.
- **Unique strings overstate some cases.** A case cited by both SCC and SCR strings counts twice. The top citing judgment has 200 citations, but excluding the top three judgments leaves the rate almost unchanged at 61.3%.
- **False matches exist.** For string matches, the hand checks found 2 wrong of 20 in the random sample and 5 wrong of the 373 that could be compared with a stated name, mostly from OCR-truncated pages or a page number that differs from the metadata. No correction was applied. The gate value has room for that; the 54.6% figure without parallel citations has little.

**"Usable" doesn't mean clean.** By a first-page check, about 80% of the corpus is scanned images with an OCR text layer, including every sampled judgment before 2010 and 68% of those from the 2010s. Text has page headers, margin letters and footnotes interleaved, and damage such as `[196112 S.C.R. 537`. Median dictionary share is 0.93–0.95 by decade, minimum 0.82. The test confirms text is readable; it doesn't confirm that every character is right.

**The corpus is narrower than "all judgments".** It holds judgments with an SCR citation (every row does), so unreported Supreme Court orders are absent and any citation to them can't resolve.

**Other limits:**
- The sample of 25 per decade gives wide per-decade estimates. Citation counts are dominated by citation-heavy judgments.
- I wrote both the detector and parser, so the extraction rate isn't fully independent of my patterns, despite the separate dev sample and hand checks.
- Metadata presence isn't accuracy. 5,179 judgments (13.5%) have a reporter year different from the decision year. Most differ by one year, which is expected, but a few differ by more.
- The bucket updates about twice a month, so a future refetch can change the frame. `results/s3_*.jsonl` record this snapshot.

**Thresholds I think are wrong, scored as written:**
- **Treatment:** counting sentences at 300 is too easy, because one judgment can supply dozens. A better test is distinct overruled decisions that resolve to a judgment in the corpus.
- **Citation resolution:** a single corpus figure hides the difference between decades, and the unresolvable foreign and High Court citations pull it down.

## 6. Effect on the PRD

**PRD-003 outcome:** "Terms prohibit collection: Stop and switch to PRD-004."

Proposed changes:
- Set the status to blocked by terms, and quote the two clauses above in section 4.
- Reopen only with Crisil's written consent covering automated access, storage and ML use.
- Don't assume another agency is a substitute until its terms have been read.
- Swap ranks 1 and 2 in the README.

**PRD-004 outcome:** all checks pass, so build as specified, with these proposed changes. No fail-branch fallback applies.

| Section | Proposed change |
|---|---|
| 4, Sources | Update to 1950–2026 and 38,392 unique English judgments (the README says ~35K). English tars total 22.69 GB. Note that the corpus is SCR-reported judgments only. |
| 4 or 7, Loader | Deduplicate on `path` (5,181 repeat rows). Use `decision_date`, because the S3 `year` is the reporter year. |
| 2, G3 and 5, Treatment | Add a filter for overruled objections and pleas. The 90% precision goal starts from 54%. A simple filter, tuned on these same 78 sentences, reached 69% (45 of 65) while keeping every true one, so it isn't an independent result. |
| 5 and 7, Citation graph | Add short-name and `(supra)` resolution, scoped to cases cited earlier in the same judgment. Without it, most treatment sentences can't be linked to a case. |
| 5, Labels | Evaluate the editorial headnote labels as a separate signal: suffixes such as "– overruled" and `Case Law Reference` tables ("relied on Para 4"). The sampled judgments with such a heading were 5 of 25 in the 2000s, 16 in the 2010s and 19 in the 2020s. Most labels are "relied on" or "referred to", so they help `followed` and `neutral` more than `overruled`. This is a post-hoc observation. |
| 5, Evaluation | Build an SCC and AIR to SCR crosswalk by mining parallel chains across the corpus. Report retrieval results by decade, or limit the headline result to 1990 onward and disclose it. Foreign and High Court citations need their own category. |
| 7, Parsing | Add a cleaning stage for page heads, margin letters and the judgment's own citation. Set `text_quality` from OCR versus born-digital. Exact-quote checks compare against OCR text, not the page image, so say so in G4. |
| 7, `bench_size` | Parse it from the PDF. Only 12.7% of `judge` values contain more than one name. This answers open question 1 in part. |
| 4, Statutes | Keep Annotated Central Acts as the working source. Treat Nyaykosh as a narrow optional addition. |
| 5, IL-PCR | Drop it as an assumed second test set until access and the non-commercial licence are checked. |
| 4, Gate | Replace the treatment and resolution checks with the versions in section 5 of this report. |

## 7. Reproduce

Run from `project-prds/data-gates/`. Set up with `python3 -m venv .venv && .venv/bin/pip install requests pyarrow pymupdf pyspellchecker`.

```sh
sh scripts/run_all.sh              # rebuild results from local data, about 40 seconds
DOWNLOAD=1 sh scripts/run_all.sh   # also refetch from S3 at the rate limit, about 25 minutes
```

A rerun from local data reproduced the scored outputs byte for byte, with fixed seeds. The hand-check verdicts depend on those seeds and this data snapshot, so a refetch that changes the sample needs fresh hand checks. The CRISIL and side-check requests were made one at a time with `scripts/polite_fetch.py` and are recorded in `results/fetch_log.jsonl`.

| Resource | Used |
|---|---|
| Raw data | 253 MB (limit 5 GB): main PDFs 168, metadata 49, dev PDFs 21, extracted text 12, other 3 |
| Results | 40 MB |
| Local venv | 513 MB |
| Wall time | About 35 minutes in total, against a limit of one working day per gate; Gate 1 stopped within about a minute |
| GPU or LLM endpoints | None |
| Cost, accounts, API keys | None |

Don't commit `raw/` or `.venv/`. `results/` also holds short judgment excerpts, which are CC-BY with attribution.
