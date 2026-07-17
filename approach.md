# Technical Approach & Decision Log

This document explains the technical architecture, design decisions, and tradeoffs made in implementing the CardioTrack CT-200 Backend API.

---

## 1. Document Parsing & Tree Reconstruction

### Ingestion Strategy
- **PDF Extraction**: Pure python extraction using `pypdf` is used to load text page-by-page.
- **Line Merging (Paragraph Re-wrapping)**: Multi-line wrapped paragraphs are merged by checking if sequential lines are part of the same block of text. List items (starting with numbers, bullets) and key-value tables (like specifications and error code mappings) are preserved as separate lines, while wrapped sentence fragments are reconstructed.
- **Chapter Sequence Validation**: To prevent list items (e.g., `4. Hypertension Stage 2: ...`) from being mistakenly parsed as level 1 chapter headings, the parser maintains an expected next-chapter counter (`1`, then `2`, then `3`...) and filters out heading candidates containing colons.
- **Parent Resolution**: A node's parent is resolved by looking back in the document hierarchy for the closest preceding node with a level strictly lower than the current node. This resolves level-skipping (e.g., `2.1.1.1` under `2.1`) and sequence anomalies (e.g., `3.4` before `3.3` both under `3.`) elegantly.

---

## 2. Versioning & Logical Matching

### Stable Path Identity
- Nodes are logically matched across versions using their section numbering path as the `logical_id` (e.g. `2.1.1.1`).
- Semantic identity is verified by computing an MD5 `content_hash` of the combined heading and body text.
- If the `content_hash` differs between `v1` and `v2`, the node is flagged as `modified`, and a unified text diff is dynamically generated using Python's `difflib.unified_diff`.

### Limitations of Path-based Matching
> [!WARNING]
> If a version update introduces a new section in the middle of a document and shifts all subsequent section numbers (e.g., `3.3` becomes `3.4`, and `3.4` becomes `3.5`), path-based matching will break logical identity because the old `3.4` will align with the new `3.4` (which might contain entirely different text).
> 
> *Mitigation*: To handle massive section shifts, a production system would combine fuzzy title matching, relative parent position, and embedding-based semantic similarity to map logical nodes, rather than relying solely on section paths.

---

## 3. Database Design

### Tech Stack Decisions
- **SQLAlchemy + SQLite**: Chosen because SQLite is self-contained, requires no server setup, and modern SQLite natively supports JSON query functions.
- **Traceability Database Schema**: 
  - `TestCaseTrace` acts as our traceability matrix, linking each individual generated `TestCase` to the source node `logical_id` and recording the exact `content_hash` of that node at the time of generation.
  - This decouples test cases from document versions, allowing selections to be pinned while detecting staleness at runtime.

---

## 4. LLM Generation & Structured Validation

### Gemini Integration & Reliability
- **Pydantic Validation**: We define a `TestCasesListModel` schema and pass it directly to Gemini's `response_schema` (leveraging native structured JSON output) to ensure correct structure.
- **Fail-safe Fallback Heuristics**: If the Gemini API call fails due to missing keys, rate limits, or network errors, the generator catches the exception and executes a deterministic fallback generator. This parses the target node's content to extract parameters/errors and outputs valid structured test cases with a warning flag, preventing backend 500 crashes.
- **Caching Policy**: To conserve API tokens, if a generation request is received for a selection that was already processed, and none of the selected nodes' content hashes have changed, the backend immediately returns the cached test cases.

---

## 5. Dynamic Staleness & Impact Detection

### Dynamic Resolution
- Staleness is checked at retrieval time:
  1. We retrieve the pinned `content_hash` from the test case's trace records.
  2. We query the active version of that node in the database (e.g., `v2`).
  3. If they don't match, we mark the test case as `is_stale: True`.
  4. We generate a unified text diff comparing the node's generation-time text to its current text, showing the tester exactly what changed (e.g., "Battery cycles revised from 300 to 250").
