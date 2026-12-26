# Database schema

PostgreSQL 18 with the pgvector extension holds everything except the uploaded files, which lie in the object storage. The tables are defined in [models.py](../backend/src/docintel/db/models.py) and created by [Alembic migrations](../backend/src/docintel/db/migrations/versions). A test compares the diagrams on this page with the models, so they show the tables as they are.

## Overview

```mermaid
erDiagram
  documents ||--o{ pages : "is read as"
  documents ||--o{ records : "contains"
  records ||--o{ line_items : "lists"
  records |o--o{ validation_issues : "has"
  documents ||--o{ validation_issues : "has"
  records ||--o{ corrections : "was changed by"
  documents ||--o{ jobs : "is processed by"
  documents ||--o{ events : "tells its history in"
  documents ||--o{ chunks : "is found by"
  records |o--o{ chunks : "is found by"
  meanings |o--o{ chunks : "is shared by"
  reconciliations ||--o{ reconciliation_pairs : "reports"
  users ||--o{ sessions : "signs in with"
```

| What the assignment asks to store | Where it is |
|---|---|
| Document metadata | `documents` |
| Extracted text | `pages.text`, and every word with its position in `pages.content` |
| Structured results | `records` and `line_items` |
| Validation errors | `validation_issues` |
| Processing history | `events` for people, `jobs` for the system, `corrections` for changed values |
| Keyword and semantic search | `chunks` and `meanings` |

## Documents and what was read from them

```mermaid
erDiagram
  documents ||--o{ pages : "document_id"
  documents ||--o{ records : "document_id"
  records ||--o{ line_items : "record_id"
  documents ||--o{ validation_issues : "document_id"
  records |o--o{ validation_issues : "record_id"
  records |o--o{ validation_issues : "related_record_id"
  records ||--o{ corrections : "record_id"
  documents {
    uuid id PK
    text filename
    varchar kind
    text media_type
    bigint size_bytes
    text sha256
    text storage_key
    varchar status
    integer run
    varchar stage
    integer page_count
    integer pages_done
    integer pages_failed
    integer invoices_expected
    integer invoices_done
    text error_code
    text error_message
    uuid uploaded_by FK
    timestamptz uploaded_at
    timestamptz started_at
    timestamptz finished_at
    timestamptz indexed_at
  }
  pages {
    uuid document_id PK, FK
    integer number PK
    varchar source
    text label
    integer first_row
    integer last_row
    float8 width
    float8 height
    integer turn
    float8 skew
    float8 ocr_confidence
    jsonb warnings
    text text
    jsonb content
    boolean starts_invoice
    jsonb sheet_plan
    jsonb invoice_part
    text error_code
    text error_message
    integer duration_ms
    timestamptz read_at
  }
  records {
    uuid id PK
    uuid document_id FK
    integer position
    integer first_page
    integer last_page
    text sheet
    integer row
    varchar document_type
    jsonb fields
    text invoice_number
    text number_key
    date invoice_date
    text supplier_name
    text supplier_key
    text customer_name
    text currency
    numeric subtotal
    numeric tax
    numeric total
    text model
    varchar review_status
    uuid reviewed_by FK
    timestamptz reviewed_at
    integer version
    timestamptz created_at
    timestamptz updated_at
  }
  line_items {
    uuid record_id PK, FK
    integer position PK
    text description
    numeric quantity
    numeric unit_price
    numeric discount_rate
    numeric discount
    numeric tax_rate
    numeric tax
    numeric amount
    jsonb evidence
    jsonb status
    text note
  }
  validation_issues {
    uuid id PK
    uuid document_id FK
    uuid record_id FK
    text code
    varchar severity
    text field
    text message
    text expected
    text actual
    uuid related_record_id FK
    timestamptz created_at
    timestamptz dismissed_at
    uuid dismissed_by FK
  }
  corrections {
    uuid id PK
    uuid record_id FK
    uuid user_id FK
    text field
    jsonb old_value
    jsonb new_value
    integer record_version
    timestamptz created_at
  }
```

- **A document is a file, a record is one invoice in it.** A PDF of a day's mail or a ledger holds hundreds of them. `records.position` keeps them in the order of the file, followed by what people typed in for a ledger or for a page that had an invoice already. `first_page`, `sheet` and `row` lead back to the place.
- **`records.fields` keeps the evidence, the columns beside it keep the values.** The JSON holds for every field the value, its status (`found`, `uncertain`, `invalid`, `rejected`, `missing`, `corrected`), how certain it is, and the page, the quote and the box it was read from. The typed columns repeat the values so that PostgreSQL can filter, sort and match them. Two things have no column, because only the checks need them: each tax with its rate, and totals that further rows of a list state for the same invoice.
- **Amounts are `numeric`**, never floating point. Unit prices keep six decimals.
- **`line_items` holds what is printed.** An invoice may name the discount and the tax of a line, as an amount or as a percentage, or neither. `line_items.status` says which values were hard to read or were entered by a person, and `line_items.note` why some of it may be wrong.
- **`records.version` goes up with every change.** Whoever saves an older version gets an error instead of overwriting somebody else's work.
- **`pages.starts_invoice`** and **`pages.sheet_plan`** keep what the AI model said about a page and about a sheet: whether an invoice starts there, and where its lists are and what each of their columns holds. **`pages.invoice_part`** keeps what it read in one part of a long invoice until the whole invoice is stored. A retry asks only about what has no answer yet.
- **`validation_issues.record_id` is empty** for problems with the whole file, such as pages that could not be read. `related_record_id` points to the other copy of a duplicate. When that copy is deleted, the record is checked again.
- **`corrections` only ever grows**: who changed which value when, from what to what.
- Deleting a document deletes everything read from it. People who leave are deactivated, and what they did stays.

## Processing

```mermaid
erDiagram
  jobs {
    uuid id PK
    uuid document_id FK
    integer run
    varchar kind
    integer part
    jsonb payload
    varchar status
    integer priority
    integer attempt
    integer failures
    timestamptz available_at
    timestamptz dispatched_at
    timestamptz started_at
    timestamptz heartbeat_at
    timestamptz finished_at
    text error_code
    text error_message
    timestamptz created_at
  }
  events {
    bigint id PK
    uuid document_id FK
    integer run
    text stage
    varchar level
    text message
    jsonb details
    uuid user_id FK
    timestamptz created_at
  }
  deleted_files {
    text storage_key PK
    timestamptz deleted_at
  }
```

- **`jobs` is the truth, the queue only carries ids.** A job is written in the same transaction as the work that leads to it. If the queue is lost, the ids are sent again from this table.
- The unique key on document, run, kind and part makes planning a step twice harmless.
- **`run`** goes up with every reprocessing. A worker that still holds a job of an earlier run finds out before it writes anything.
- `heartbeat_at` shows that a worker is alive. When it stops, another worker takes the job over.
- Lower `priority` goes first, so a file of 1,000 pages does not hold up a receipt.
- `events` is written for people, in sentences.
- `deleted_files` is nearly always empty. It names the files of deleted documents until they have left the object storage too, so none is forgotten there when the storage does not answer.

## Search

```mermaid
erDiagram
  meanings |o--o{ chunks : "meaning_id"
  chunks {
    uuid id PK
    uuid document_id FK
    uuid record_id FK
    varchar kind
    integer page
    text text
    tsvector words
    uuid meaning_id FK
  }
  meanings {
    uuid id PK
    varchar kind
    text digest
    vector(384) embedding
    timestamptz created_at
  }
```

- **`chunks.words`** is the full-text index (GIN). Pieces of pages, one sentence for each invoice, and one entry for each article that was bought.
- **`chunks.record_id`** names the invoice that a text belongs to. Pages have it too, so that a filter leads straight to the texts of the invoices that pass it. It is empty for pages without an invoice.
- **`meanings` holds each distinct text once**, however many invoices contain it. In an index with thousands of copies of the same few vectors, a search moves from copy to copy and misses the rare ones. With one entry per text, all of 200 rare articles were found among 100,000 invoices.
- The vector index is HNSW with cosine distance, `m = 24` and `ef_construction = 128`.
- Vectors that no document uses any more are removed every night.

## Cross-checks

```mermaid
erDiagram
  reconciliations ||--o{ reconciliation_pairs : "reconciliation_id"
  reconciliations {
    uuid id PK
    text name
    jsonb left_documents
    jsonb right_documents
    jsonb summary
    uuid created_by FK
    timestamptz created_at
  }
  reconciliation_pairs {
    uuid reconciliation_id PK, FK
    integer position PK
    varchar status
    text matched_on
    jsonb left
    jsonb right
    jsonb differences
    jsonb not_compared
  }
```

- Both sides of a pair are copied into the report, so it still says what was found when a value is corrected later.
- `status` is `matched`, `mismatched`, `left_only` or `right_only`.

## People and systems

```mermaid
erDiagram
  users ||--o{ sessions : "user_id"
  users |o--o{ api_keys : "created_by"
  users {
    uuid id PK
    text email
    text name
    varchar role
    text password_hash
    boolean active
    timestamptz created_at
  }
  sessions {
    text token_hash PK
    uuid user_id FK
    timestamptz created_at
    timestamptz expires_at
  }
  api_keys {
    uuid id PK
    text name
    text prefix
    text key_hash
    varchar role
    uuid created_by FK
    timestamptz created_at
    timestamptz last_used_at
    timestamptz revoked_at
  }
```

- Passwords are hashed with Argon2id. Of session tokens and API keys only a SHA-256 hash is stored, so a copy of the database signs nobody in.
- `role` is `viewer`, `reviewer` or `admin`, for people and for keys.

## Indexes that carry the load

| Index | For |
|---|---|
| `ix_documents_status_id` | The inbox, filtered by status, newest first |
| `ix_records_review_status` | The next invoice that waits for a person |
| `ix_records_number_key` | Duplicates and search by number |
| `ix_records_supplier_key` | Search by the name of a supplier |
| `ix_records_total_invoice_date` | Duplicates under another number, search by amount |
| `ix_jobs_not_done` | Open and failed jobs only. Finished ones don't slow it down |
| `ix_chunks_words` | Keyword search |
| `ix_chunks_record_id` | Search within a few invoices, for example those of one supplier |
| `ix_meanings_embedding` | Semantic search |
| `ix_chunks_meaning_id_id` | From a meaning to the newest invoices that have it |

All ids are UUID version 7. They sort by time of creation, so new rows are added at the end of an index instead of all over it.

## Migrations

`docintel migrate` brings a database to the latest version and is run by Docker Compose before anything else starts. Every migration can be undone: `docintel migrate --back-to 0001` returns to that version, and what later ones added is lost. The tests build the database with the migrations, go all the way back and forward again, and compare the result with the models.
