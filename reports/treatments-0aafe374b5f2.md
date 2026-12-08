# Treatments: Snapshot `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`

Extractor version `citations-7`. These labels are pattern-only silver labels: signal words in the Citing Judgment's own sentences, with no model. This report does not measure their precision. Only the Day 8 audit measures it.

Scope: the whole `cite` run, that is every Judgment with cleaned text and all their Citations, from cleaned text of Snapshot(s) `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`.

## Treatments of Resolved Citations

Each Resolved Citation has one pattern Treatment. `neutral` means no Treatment sentence.

| Label | Citations |
|---|---|
| followed | 463 |
| distinguished | 289 |
| doubted | 65 |
| overruled | 183 |
| neutral | 589158 |

## Treatment sentences

A sentence is linked when it holds a Resolved Citation, so it names a Cited Judgment. A `multi_case` sentence names two or more distinct cases, so it gives no label.

| | Count |
|---|---|
| Treatment sentences | 12693 |
| Linked to a case | 1223 (9.6%) |
| multi_case sentences | 655 |
| Cited Judgments with an `overruled` Treatment | 82 |

## Headnote labels

Headnote labels are editorial silver labels. The editor of the reporter wrote them after a list of cases ("– overruled") or in a `Case Law Reference` table. The Citing Judgment did not write them. Thus this section keeps them apart from the pattern labels above. This report does not measure their precision.

Each Resolved case in a label's list has one `headnote` Treatment. A list and a table can label one case twice. Thus the table also counts distinct (Citing Judgment, Cited Judgment) pairs.

| Label | Treatments | Pairs |
|---|---|---|
| followed | 33193 | 23625 |
| distinguished | 2543 | 1716 |
| doubted | 7 | 6 |
| overruled | 201 | 98 |
| neutral | 45577 | 34691 |

| | Count |
|---|---|
| Judgments with a headnote label | 11803 |
| Cited Judgments with a headnote `overruled` | 95 |
| Appeal outcomes, not labelled | 208 |
| Headnote cases with no Resolved Citation | 21984 |

An appeal outcome ("affirmed", "reversed", "set aside", "modified") is about the decision under appeal. It is not a Treatment of a precedent. Thus it gets no label.

### Agreement with pattern labels

Pairs with a headnote label. A pair's label is the strongest of its Treatments from that source (overruled, doubted, distinguished, followed, neutral).

| Headnote label | pattern followed | pattern distinguished | pattern doubted | pattern overruled | pattern neutral |
|---|---|---|---|---|---|
| followed | 81 | 19 | 8 | 8 | 23461 |
| distinguished | 8 | 76 | 1 | 0 | 1631 |
| doubted | 1 | 0 | 1 | 0 | 4 |
| overruled | 1 | 0 | 0 | 22 | 75 |
| neutral | 91 | 32 | 12 | 22 | 33630 |
