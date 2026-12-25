# Product

<!-- impeccable:product-schema 1 -->

Written from the project assignment and the running code. Nobody could be interviewed, so statements marked *(inferred)* are assumptions to confirm.

## Platform

web

## Stack

Delegated by the assignment, which suggests React or Next.js and leaves the rest open: Next.js 16 with React 19 and Tailwind CSS 4 in `frontend/`, talking to the FastAPI service in `backend/`.

## Users

**Reviewer: finance operations or accounts payable staff.** They receive thousands of invoices, receipts and spreadsheets a day. Today they retype details, check the arithmetic and compare documents by hand. Their job here is to clear the documents the system was unsure about, correctly and quickly. They work at a desk on a wide monitor, for hours at a time, with the keyboard and a number pad as much as the mouse *(inferred)*.

**Finance lead (admin).** Wants to know what is waiting, what failed and why, and whether two sets of documents agree. Removes documents and retries failed work.

**Viewer.** Looks up a past invoice, sees what was on it and who approved it. Changes nothing.

## Product Purpose

Turn a pile of business documents into checked, structured, searchable data, and spend people's attention only on what needs judgement.

Success means: a reviewer can decide each flagged invoice without opening the original in another program, nothing wrong is presented as certain, and a failed page or file is visible and can be retried.

## Positioning

Every value on screen points to the place on the page it was read from. The arithmetic is done again by ordinary code, not by the model that read the page. A value that cannot be found in the document is left out and reported, never filled in with a guess.

## Operating Context

- Documents arrive in batches: digital PDFs, scans and phone photos, Excel workbooks with several sheets, CSV exports. A single PDF can run to about 1,000 pages and hold hundreds of invoices.
- Processing takes from a second to many minutes. People upload and carry on with other work.
- Checking one set against another is a routine of its own: supplier PDFs against other PDFs, and PDFs against an Excel ledger.
- Input quality varies: skewed scans, faint receipts, damaged or password-protected files.
- Reviewed data leaves as CSV for other finance systems.

## Capabilities and Constraints

- Upload many files at once (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV). The same file uploaded twice is recognised.
- Live progress for each document: pages read, invoices extracted, pages that failed.
- Extracted fields: invoice number, invoice date, supplier, customer, subtotal, discount, shipping, tax, total, currency and line items. Each carries its state (found, uncertain, invalid, not in the document, missing, corrected) and its source: the page and position, or the sheet and cell.
- Checks: missing fields, unreadable amounts and dates, sums that do not add up, duplicates.
- Corrections run through the same checks. Two people editing one invoice cannot overwrite each other silently. Every change is kept with who, when, old and new value.
- Decisions: approve, reject, reopen.
- Search by invoice number, words and meaning, with filters and CSV export.
- Cross-check of two sets of documents: matched, different (with the difference), only on one side.
- Failed work can be retried for one step or for the whole document.
- Roles: viewer, reviewer, admin. Accounts are created by an administrator on the command line; there is no sign-up and no password reset by email.
- Words used in the interface: *document* (a file), *invoice* (one invoice, receipt or credit note inside it), *issue* (something a check found), *cross-check* (comparing two sets).
- Interface language is English *(inferred)*. Documents may be in other languages and currencies.

## Brand Commitments

The product is called "AI Doc System". Nothing else is given.

## Evidence on Hand

- Generated invoices, receipts, scans and ledgers with known answers, from `backend/evaluation/`.
- Public labelled invoice and receipt sets used for evaluation.
- Measured accuracy and timing go into `docs/evaluation-report.md`.
- There are no customers, testimonials, logos or usage figures. Do not invent any.

## Product Principles

1. **Show the source beside the claim.** A value and the place it was read from are never more than a glance apart.
2. **Uncertain looks uncertain.** Withheld, doubtful and corrected values are told apart from found ones at first sight.
3. **Attention goes where judgement is needed.** Whatever passed every check stays quiet.
4. **Failure is ordinary and recoverable.** Say what failed, what still works and what to do next.
5. **The next piece of work is one action away.**

## Accessibility & Inclusion

Target is WCAG 2.2 level AA *(inferred)*. The whole review task can be done from the keyboard. State is never shown by colour alone.
