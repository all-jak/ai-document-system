# Test results

The complete run on 25 December 2026, on a desktop computer with four cores, 8 GB of memory, Windows 10, Python 3.14, Node 24 and Edge 159.

| Suite | Passed | Failed | Skipped | Time | Command |
|---|---:|---:|---:|---:|---|
| Backend, without services | 1,960 | 0 | 0 | 3 min | `scripts/test_backend.sh` |
| Backend, with PostgreSQL and Redis | 401 | 0 | 0 | 4 min | `scripts/test_backend.sh services workflow api` |
| Web app | 699 | 0 | 0 | 1 min | `pnpm test` |
| The whole system in a browser | 51 | 0 | 0 | 5 min | `pnpm test:e2e` |

The linters and type checkers of both parts report nothing. The tests go through 98 % of the lines of the backend.

**The AI model in these tests is a stand-in.** It answers in the way a provider does, through the same library and over the same protocol, with answers that are known beforehand. So the tests show that the system does the right thing with an answer, not that a real model gives a good one. That is what the [evaluation](evaluation-report.md) is for, and it hasn't been run yet. PostgreSQL, Redis and the OCR are the real ones.

## What the backend tests cover

| Topic | Tests | What they make sure of |
|---|---:|---|
| Document processing | 202 | The type of a file is told from its content. PDF, JPG, PNG, TIFF, XLSX, XLS and CSV are read page by page, long PDFs in batches, and divided into their invoices. |
| OCR | 124 | The real models read clean scans, dim, blurred and tilted photos, and pages that lie on their side. A blank page yields nothing. |
| Spreadsheet parsing | 102 | Lists with one invoice or one line item in each row, several sheets, damaged cells, separators and encodings of CSV files. |
| AI extraction | 788 | Every provider can be set up, gets the key, the text and the pictures, and its refusals are understood. A value that isn't on the page is withheld, a doubtful one is marked, a missing one stays empty. Dates and amounts of many countries are understood. Long documents are read in parts. |
| Validation | 227 | Missing fields, sums and taxes that don't fit, impossible dates, duplicates. Just as important: what is right raises no alarm. |
| API endpoints | 88 | Uploads, progress, results, search, corrections, failed jobs, exports. Who may do what, limits, keys, and what an error says. |
| Failure scenarios | 61 | Workers that die, services that are down, files that are read only in part, and trying again. |
| Search and cross-checks | 160 | Numbers, words and meaning, filters, and PDF against PDF or workbook. |
| Corrections and decisions | 45 | Every correction is checked again and kept with who made it. Two people can't overwrite each other. |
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
| Two people correct the same invoice | The second one is shown what the first one changed, and nothing is lost. | [test_records.py](../backend/tests/api/test_records.py), [interruptions.spec.ts](../frontend/e2e/interruptions.spec.ts) |
| The network or the session ends while somebody works | What was typed stays, and one more press saves it. | [interruptions.spec.ts](../frontend/e2e/interruptions.spec.ts) |
| Somebody presses "Approve" twice by accident | One invoice is approved, not the next one unread. | [review.spec.ts](../frontend/e2e/review.spec.ts) |

## In the browser

Playwright starts a fresh installation, uploads the files in [samples](../samples) and goes through the app at desktop size and as a phone: signing in, uploading, reviewing, correcting, searching, comparing, and trying a failed file again. Every screen is also checked with axe for barriers to people who use a keyboard or a screen reader. It finds none.

## What was not run

- **No real AI model was asked.** There was no access to one. The stand-in knows the answers to the documents of the tests and the samples.
- **The evaluation** needs a real model and hasn't been run either. So nothing is known yet about how well invoices are read.
- **The Docker images were never built**, and the workflow for GitHub never ran, because this computer has no Docker and the repository isn't on GitHub yet. Instead, the same services ran here without containers, in production mode behind the same proxy, and passed the [smoke test](../scripts/smoke_test.py). Linters for Dockerfiles, Compose and GitHub workflows report nothing, and every Python package exists for Linux.
- **Only Edge** was used. Firefox and Safari were not tried.
