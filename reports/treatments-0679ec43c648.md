# Treatments: Snapshot `0679ec43c6482b24ebb127151e20229714be98220c790285770996fd2fad6e44`

Extractor version `citations-7`. These labels are pattern-only silver labels: signal words in the Citing Judgment's own sentences, with no model. This report does not measure their precision. Only the Day 8 audit measures it.

Scope: the whole `cite` run, that is every Judgment with cleaned text and all their Citations, from cleaned text of Snapshot(s) `0679ec43c6482b24ebb127151e20229714be98220c790285770996fd2fad6e44`.

## Treatments of Resolved Citations

Each Resolved Citation has one pattern Treatment. `neutral` means no Treatment sentence.

| Label | Citations |
|---|---|
| followed | 246 |
| distinguished | 128 |
| doubted | 46 |
| overruled | 127 |
| neutral | 303591 |

## Treatment sentences

A sentence is linked when it holds a Resolved Citation, so it names a Cited Judgment. A `multi_case` sentence names two or more distinct cases, so it gives no label.

| | Count |
|---|---|
| Treatment sentences | 4673 |
| Linked to a case | 678 (14.5%) |
| multi_case sentences | 325 |
| Cited Judgments with an `overruled` Treatment | 44 |

## Headnote labels

Headnote labels are editorial silver labels. The editor of the reporter wrote them after a list of cases ("– overruled") or in a `Case Law Reference` table. The Citing Judgment did not write them. Thus this section keeps them apart from the pattern labels above. This report does not measure their precision.

Each Resolved case in a label's list has one `headnote` Treatment. A list and a table can label one case twice. Thus the table also counts distinct (Citing Judgment, Cited Judgment) pairs.

| Label | Treatments | Pairs |
|---|---|---|
| followed | 20380 | 13676 |
| distinguished | 1728 | 1122 |
| doubted | 5 | 4 |
| overruled | 177 | 80 |
| neutral | 32446 | 24364 |

| | Count |
|---|---|
| Judgments with a headnote label | 7124 |
| Cited Judgments with a headnote `overruled` | 77 |
| Appeal outcomes, not labelled | 158 |
| Headnote cases with no Resolved Citation | 11345 |

An appeal outcome ("affirmed", "reversed", "set aside", "modified") is about the decision under appeal. It is not a Treatment of a precedent. Thus it gets no label.

### Agreement with pattern labels

Pairs with a headnote label. A pair's label is the strongest of its Treatments from that source (overruled, doubted, distinguished, followed, neutral).

| Headnote label | pattern followed | pattern distinguished | pattern doubted | pattern overruled | pattern neutral |
|---|---|---|---|---|---|
| followed | 53 | 14 | 7 | 5 | 13566 |
| distinguished | 8 | 60 | 1 | 0 | 1053 |
| doubted | 0 | 0 | 1 | 0 | 3 |
| overruled | 1 | 0 | 0 | 20 | 59 |
| neutral | 74 | 24 | 8 | 20 | 23623 |
