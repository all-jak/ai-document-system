# Test results

The complete run on 26 December 2026, on a desktop computer with four cores, 8 GB of memory, Windows 10, Python 3.14, Node 24 and Edge 159.

| Suite | Passed | Failed | Skipped | Time | Command |
|---|---:|---:|---:|---:|---|
| Backend, without services | 2,072 | 0 | 0 | 3 min | `bash scripts/test_backend.sh` |
| Backend, with PostgreSQL and Redis | 412 | 0 | 0 | 4 min | `bash scripts/test_backend.sh services workflow api` |
| Web app | 713 | 0 | 0 | 1 min | `pnpm test` |
| The whole system in a browser | 53 | 0 | 0 | 5 min | `pnpm test:e2e` |

The linters and type checkers of both parts report nothing. The tests go through 98 % of the lines of the backend.

On 27 December 2026 everything also passed [on GitHub](https://github.com/all-jak/ai-document-system/actions/runs/52134898792), on Linux and with Chromium. By then there were 2,099 tests that need no services. One of them is skipped there, because it is about the drive letters of Windows. The [workflow](../.github/workflows/ci.yml) runs again with every change to `main`. It also builds the Docker images, starts everything with Compose, and lets the [smoke test](../scripts/smoke_test.py) sign in, send an invoice and find it again.

The first runs there failed. Two tests relied on Windows paths and on a fast machine, and were corrected. The PostgreSQL that comes with the Python packages crashed on some of the machines, because its pgvector uses instructions that their processors lack. The workflow now uses the image from [compose.yaml](../compose.yaml).

On 28 December 2026, after supplier and customer had been seen swapped and that was fixed, the backend ran again on the first computer: 2,118 tests without services and 412 with PostgreSQL and Redis, all passed. So did the 713 tests of the web app. The browser tests were not run again there.

**The AI model in these tests is a stand-in.** It answers in the way a provider does, through the same library and over the same protocol, with answers that are known beforehand. So the tests show that the system does the right thing with an answer, not that a real model gives a good one. That is what the [evaluation](evaluation-report.md) is for. PostgreSQL, Redis and the OCR are the real ones.

## What the backend tests cover

| Topic | Tests | What they make sure of |
|---|---:|---|
| Document processing | 229 | The type of a file is told from its content. PDF, JPG, PNG, TIFF, XLSX, XLS and CSV are read page by page, long PDFs in batches, and divided into their invoices. |
| OCR | 130 | The real models read clean scans, dim, blurred and tilted photos, pages that lie on their side, and pictures on digital pages. A blank page is told from one that can't be made out. |
| Spreadsheet parsing | 102 | Lists with one invoice or one line item in each row, several sheets, damaged cells, separators and encodings of CSV files. |
| AI extraction | 827 | Every provider can be set up, gets the key, the text and the pictures, and its refusals are understood. A value that isn't on the page is withheld, a doubtful one is marked, a missing one stays empty. Dates and amounts of many countries are understood. Long documents are read in parts. |
| Validation | 253 | Missing fields, sums and taxes that don't fit, impossible dates, duplicates. Just as important: what is right raises no alarm. |
| API endpoints | 90 | Uploads, progress, results, search, corrections, failed jobs, exports. Who may do what, limits, keys, and what an error says. |
| Failure scenarios | 66 | Workers that die, services and models that are missing, files that are read only in part, and trying again. |
| Search and cross-checks | 177 | Numbers, words and meaning, filters, and PDF against PDF or workbook. |
| Corrections and decisions | 46 | Every correction is checked again and kept with who made it. Two people can't overwrite each other. |
| Accounts, database, operation | 48 | Sign-in, roles, keys, migrations up and down, and that the documented schema is the real one. |
| The evaluation itself | 516 | That invoices made for measuring say what their answers claim, and that mistakes are counted right. |

## When something goes wrong

| What happens | What the system does | Where that is tested |
|---|---|---|
| A file is damaged or cut off | It fails at once and says why. The other files go on. | [test_pdf.py](../backend/tests/unit/test_pdf.py), [test_spreadsheet.py](../backend/tests/unit/test_spreadsheet.py), [test_image.py](../backend/tests/unit/test_image.py) |
| One page of a long PDF is damaged | The invoices on the other pages are kept, the page is named, and only that page is read again. | [test_processing.py](../backend/tests/workflow/test_processing.py), [test_reprocessing.py](../backend/tests/workflow/test_reprocessing.py) |
| A PDF needs a password | It fails at once, with the reason. | [test_processing.py](../backend/tests/workflow/test_processing.py) |
| A file is empty, isn't what its name says, or unpacks to an enormous size | It is refused. | [test_files.py](../backend/tests/unit/test_files.py) |
| An upload is too large, or has too many files | It is refused before it is read to the end. | [test_documents.py](../backend/tests/api/test_documents.py), [test_system.py](../backend/tests/api/test_system.py) |
| Nothing can be made out on a scan | It isn't taken for a blank page. A person is told. | [test_ocr.py](../backend/tests/ocr/test_ocr.py) |
| No AI model is set up, or its key is refused | The file says which setting is missing or wrong. One press tries it again, without reading its pages anew. | [test_ai.py](../backend/tests/extraction/test_ai.py), [test_recovery.py](../backend/tests/workflow/test_recovery.py) |
| The AI provider is busy or can't be reached | The question is asked again after growing pauses. Then the job goes back in line for as long as the provider asks. After four failures in a row a person is told. | [test_ai.py](../backend/tests/extraction/test_ai.py), [test_recovery.py](../backend/tests/workflow/test_recovery.py) |
| The model answers in the wrong form, or contradicts itself | It is told what is wrong and asked again, twice at most. | [test_ai.py](../backend/tests/extraction/test_ai.py), [test_sheets.py](../backend/tests/extraction/test_sheets.py), [test_splitting.py](../backend/tests/extraction/test_splitting.py) |
| The model makes a value up | The value is withheld and the field marked, because it isn't on the page. | [test_invoices.py](../backend/tests/extraction/test_invoices.py), [test_grounding.py](../backend/tests/unit/test_grounding.py) |
| One invoice of a file can't be extracted | The others are kept, and only that one is tried again. | [test_partial_results.py](../backend/tests/workflow/test_partial_results.py), [test_reprocessing.py](../backend/tests/workflow/test_reprocessing.py) |
| One part of a very long invoice can't be read | The other parts are kept, and only this one is asked about again. | [test_partial_results.py](../backend/tests/workflow/test_partial_results.py) |
| A worker dies in the middle of a file | Another one takes over where it stopped. A file that kills every worker is given up. | [test_recovery.py](../backend/tests/workflow/test_recovery.py) |
| Redis is down, or loses its queue | Uploads still work. The jobs are kept in the database and sent again. | [test_recovery.py](../backend/tests/workflow/test_recovery.py) |
| The database can't be reached | Jobs go back in line, and the server says that it isn't ready. | [test_queue.py](../backend/tests/services/test_queue.py), [test_system.py](../backend/tests/api/test_system.py) |
| The model for searching by meaning can't be loaded | Everything is found by its words. The rest is added as soon as the model is there. | [test_without_the_search_model.py](../backend/tests/workflow/test_without_the_search_model.py) |
| Two people correct the same invoice | The second one is shown what the first one changed, and nothing is lost. | [test_records.py](../backend/tests/api/test_records.py), [interruptions.spec.ts](../frontend/e2e/interruptions.spec.ts) |
| The network or the session ends while somebody works | What was typed stays, and one more press saves it. | [interruptions.spec.ts](../frontend/e2e/interruptions.spec.ts) |
| Somebody presses "Approve" twice by accident | One invoice is approved, not the next one unread. | [review.spec.ts](../frontend/e2e/review.spec.ts) |

## In the browser

Playwright starts a fresh installation, uploads the files in [samples](../samples) and goes through the app at desktop size and as a phone: signing in, uploading, reviewing, correcting, searching, comparing, and trying a failed file again. Every screen is also checked with axe for barriers to people who use a keyboard or a screen reader. It finds none.

## How long it takes without the AI model

The whole [measurement](../backend/evaluation/run.py) was rehearsed on this computer, with a stand-in that answers at once. So these are the times of everything else: reading, OCR, checks, saving and searching. A real model adds the time that its answers take.

| What | Half within | 95 % within |
|---|---:|---:|
| A digital page, from the start of the upload until it is checked | 0.3 s | 0.4 s |
| A scanned page | 4.2 s | 5.8 s |
| A bad photo | 4.5 s | 6.8 s |
| An Excel workbook | 0.35 s | 0.37 s |
| A search among 12,247 invoices | 0.04 s | 0.05 s |

| What was done once | Ready after | Searchable after |
|---|---:|---:|
| A PDF of 1,014 pages with 945 invoices | 1 min 19 s | 1 min 28 s |
| A CSV file of 5,000 rows | 15 s | 1 min 6 s |
| A comparison of these 5,000 rows with a ledger of 4,780 | 2 s | – |

No page of the 126 healthy files was lost. All 15 broken or unrelated files ended the way they should, and all 40 copies of earlier invoices were noticed. How well a real model reads is another question, and this rehearsal doesn't answer it.

## What was not run

- **These tests with a real AI model.** The stand-in knows the answers to the documents of the tests and the samples. A real model was only asked for the [evaluation](evaluation-report.md).
- **The whole evaluation.** The free access to the model was enough for about 150 invoices of 1,700, and not for the PDF of 1,000 pages.
- **The Docker images on a server.** They were built and passed the smoke test on GitHub's machines, for a few minutes at a time. The browser tests ran without containers.
- **Firefox and Safari.** Only Edge and Chromium were used.
