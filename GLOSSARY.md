# Indian Legal Research Agent

Answers Indian legal research questions from Supreme Court judgments, cites passages, and warns when a cited judgment may no longer be good law.

## Corpus

**Judgment**:
One Supreme Court decision in the corpus, identified by its source `path`. Rows repeating a `path` are the same Judgment.
_Avoid_: Case, order, document

**Snapshot**:
A recorded state of the public judgment bucket, fixed by a content-hashed manifest of the files used. Every derived artefact names the Snapshot it was built from.
_Avoid_: Version, dump, release

**Decision date**:
The date a Judgment was decided. It is the only date used for date logic.
_Avoid_: Year, judgment year

**Reporter year**:
The year of the law report a Judgment appears in, as used in the bucket's partitions. Never used for date logic.
_Avoid_: Decision year

**Text quality**:
Whether a Judgment's text came from existing OCR over a scanned page (`ocr`) or was produced digitally (`born_digital`). OCR text is readable but not guaranteed exact character for character.
_Avoid_: Text confidence, scan quality

**Unknown-token share**:
The share of word tokens of three or more letters that are not in the fixed English and legal word list. The parsing comparison uses it as a model-free text-quality measure; lower is better. It is not the Text quality classification.
_Avoid_: Text-quality score, error rate

**Bench size**:
The number of judges who heard a Judgment, read from its coram block. Unknown when it can't be read, never assumed to be one.
_Avoid_: Judge count, panel size

**Opinion**:
One reasoned writing inside a Judgment, by one judge or by judges who join it, such as the leading, concurring or dissenting opinion. Every Judgment has at least one Opinion; Opinions are counted in the order they appear, and an Opinion's author is recorded when it can be read.
_Avoid_: Separate judgment, concurrence (for the whole unit)

**Pinpoint paragraph**:
A numbered paragraph of a Judgment's cleaned text, the unit a citation or quote points to. It is identified by its Opinion and its number, because paragraph numbers can restart in each Opinion.
_Avoid_: Passage number, para ref

## Citations

**Citation**:
One mention, inside a Judgment's text, of another court decision. A full citation string, a case name, a Short name and a Supra mention are each a separate Citation, even when they point to the same decision. Each Citation has a place: its Opinion, its Pinpoint paragraph and its position in the cleaned text.
_Avoid_: Reference, cite, link

**Citing Judgment**:
The Judgment whose text contains a Citation.

**Cited Judgment**:
The Judgment a Citation points to, once it is Resolved.

**Resolution**:
Linking a Citation to exactly one Cited Judgment in the corpus metadata. A Citation is Resolved or Unresolved; there is no partial link. The resolution method records how the link was made.
_Avoid_: Matching, lookup

**Ambiguous citation**:
An Unresolved Citation that matches more than one Judgment. It is never linked to any of them.

**Citation category**:
The kind of court a Citation points to: `supreme_court`, `high_court`, `foreign` or `unknown`. Only `supreme_court` Citations can be Resolved, because the corpus holds only Supreme Court Judgments.
_Avoid_: Citation type

**Supra mention**:
A Citation that names a case and adds "(supra)", meaning "cited above in this Judgment", for example "Ram Singh (supra)". It is Resolved only to a case cited earlier in the same Judgment.
_Avoid_: Back-reference

**Short name**:
A Citation that names a case by a shortened name only, without "(supra)", for example "Kesavananda". Like a Supra mention, it is Resolved only to a case cited earlier in the same Judgment.
_Avoid_: Nickname, popular name

**Parallel citation**:
Two or more citation strings for the same decision in different law reports, written together and joined by `:` or `=`, for example "(1973) 4 SCC 225 : AIR 1973 SC 1461". Each string is its own Citation.

**Generic party**:
A party name shared by too many cases to identify one, such as "State of Punjab", "Union of India" or "Commissioner of Income Tax". A Generic party is never used as a Short name.

## Treatment

**Treatment**:
What a Citing Judgment itself does with a Cited Judgment, given as one label: `followed`, `distinguished`, `doubted`, `overruled` or `neutral`. A sentence that only reports what some other case did ("X was overruled in Y") is not a Treatment of X by the Citing Judgment.
_Avoid_: Citation type, history

**Treatment sentence**:
The sentence in the Citing Judgment that gives a Treatment its label. A `neutral` Treatment has none.

**Headnote label**:
A label that the editor of the reporter writes after a list of cases ("– overruled") or in a `Case Law Reference` table. It uses the same labels as a Treatment. It is not the Citing Judgment's own act. `cite` stores it as a Treatment with `source: headnote`. The Treatment report shows it apart from the pattern labels. An appeal outcome ("affirmed", "set aside") is not a Headnote label.
_Avoid_: editorial Treatment

## Evaluation

**Chunk**:
A searchable piece of a Judgment: one numbered Pinpoint paragraph, one part of a long paragraph or headnote split at sentence boundaries (at most 400 words), or one part of the whole text of a Judgment with no numbered paragraphs. A chunk with paragraph NULL and section `body` is a body window.
_Avoid_: Block, fragment

**Chunk vector**:
The `bge-m3` vector for a Chunk, stored as `halfvec(1024)` in the `chunk_vectors` table. It is in its own table, so `embed` never writes to `chunks` or its BM25 index. A vector row records the model and the chunker version that made it.
_Avoid_: Embedding column, chunk embedding

**Judgment start line**:
In a Judgment with no numbered paragraphs, the line where the judgment proper starts: a delivery line ("The Judgment of the Court was delivered by ..."), a line that is only `JUDGMENT`, or a judge's name opening the judgment. Only body Chunk windows that start at or after it give Masked cases. The text before it is the editor's headnote, "referred to" lists and counsel. A Judgment with no such line keeps all its windows.
_Avoid_: body start, judgment body

**Masked case**:
One retrieval test case made from a numbered Pinpoint paragraph, or from a body Chunk window that starts at or after its Judgment start line in a Judgment with no numbered paragraphs. Every Citation that overlaps the paragraph or window is replaced by `[CITATION]`, and the rest is the query. The search may return only Judgments decided strictly before the Citing Judgment. Its Gold set holds only Judgments cited by a Citation that starts in the paragraph or window.
_Avoid_: Test query, probe

**Near-marker leak**:
A Gold party word of at least four letters, not part of a Generic party, that sits within six words of a `[CITATION]` marker in a query. It names the case even when the word is too common to be distinctive. A Masked case with one is dropped as `leak_name`.
_Avoid_: adjacent-name leak

**May-leak case**:
A Masked case whose query still holds a Gold party word of at least four letters, not part of a Generic party, after masking. The word was too common for the drop rules. `retrieval-eval` flags these cases. It reports each metric with and without them, because the leaks help BM25 and exact-match more than dense search and so can change the order of the configurations. It does not drop them.
_Avoid_: possible leak, flagged case

**Gold set**:
The Judgments that a Masked case counts as correct answers: every Resolved Cited Judgment of its paragraph that has text and an earlier Decision date. Other Judgments can also be relevant, so scores against a Gold set are pessimistic.
_Avoid_: Ground truth, labels
