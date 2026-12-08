# 08: Statute-section keys

**What to build:** A committed Act list built from the titles of the Annotated Central Acts dataset plus common abbreviations, a pure section-key extractor in the package, and `chunk` storing the keys of each chunk in `section_keys`. See the [spec](../spec.md), stories 26 and 35, and *Implementation Decisions* ("Annotated Central Acts").

**Blocked by:** 07

**Status:** ready-for-agent

- [x] The Act list is a committed file (title, short forms, key) with the dataset's record id. It adds CrPC, IPC, CPC, BNS, BNSS, and "Article" for the Constitution.
- [x] "Section 438 CrPC", "s. 438 of the Code of Criminal Procedure, 1973", "Sec. 438 Cr.P.C." and "section 438 of the Code" (after the Code was named) all give `crpc-1973:438`.
- [x] A mention with no Act named before it gives no key.
- [x] The extractor is pure and has unit tests that come first.
- [ ] Record under `## Comments` the share of chunks with at least one key, after the run in ticket 16.

## Comments

The Act list is `packages/indian-sc-judgments-mcp/src/indian_sc_judgments_mcp/search/acts.json`. It records Zenodo record `5088102`, the dataset's licence and the 20 most cited Acts. The dataset's 13 MB zip returned 403 (unusual traffic) from this machine, so the list was built from the dataset's titles that the PRD and the corpus use. Extend `acts.json` from the dataset when the download is available; the extractor reads the file and needs no code change.

The share of chunks with at least one key is recorded after the full-corpus run in ticket 16.
