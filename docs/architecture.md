# Design

What the system does, how it is put together, and why each significant choice was made. The tables are described in [database-schema.md](database-schema.md), the measured results in [evaluation-report.md](evaluation-report.md).

## The problem

A finance team receives thousands of invoices, receipts and spreadsheets a day. Some PDFs run to about 1,000 pages. People retype the details, check the arithmetic by hand, and compare documents with each other: one PDF against another, and PDFs against Excel ledgers.

The system takes over the retyping, the arithmetic and the comparison. People keep the judgement calls, so the interface is built around reviewing what the system was unsure of.

## Principles

1. **Nothing is invented.** Every extracted value points at the text it came from. A value that can't be found there is withheld and reported, never shown as fact. Only on a scan, where the OCR may have missed it, is it shown, and then marked for a person to compare with the picture.
2. **The model reads, the code calculates.** An AI model finds the values and copies them exactly as printed. Turning them into amounts and dates, and all arithmetic, happens in ordinary tested code.
3. **A failure stays small.** One bad page does not fail a file of 1,000 pages. One bad file does not fail an upload.
4. **The same checks everywhere.** The same validation code runs after extraction, after a correction by a person, and in the evaluation.

## Overview

```mermaid
flowchart LR
  subgraph Outside
    UI["Browser"]
    EXT["Other systems<br/>(API key)"]
  end
  EDGE["Caddy<br/>HTTPS, one address"]
  WEB["Next.js<br/>web app"]
  API["FastAPI<br/>/v1 and live progress"]
  subgraph Workers["Workers, one group for each kind of work"]
    direction TB
    Q1["pages<br/>text layer, OCR"]
    Q2["extract<br/>asks the AI model"]
    Q3["index<br/>words and vectors"]
    Q4["control<br/>inspect, finish, recover"]
  end
  PG[("PostgreSQL + pgvector<br/>results, jobs, search")]
  RD[("Redis<br/>queue, live messages, rate limits")]
  OBJ[("Files<br/>disk or S3")]
  LLM["AI model<br/>of any provider"]

  UI --> EDGE
  EXT --> EDGE
  EDGE --> WEB
  EDGE --> API
  API --> PG & OBJ & RD
  RD --> Workers
  Workers --> PG & OBJ & RD
  Q2 --> LLM
```

### How a document moves through

```mermaid
flowchart TD
  U["Upload"] --> S{"Type, size and<br/>signature valid?"}
  S -- no --> R["Refused with a reason"]
  S -- yes --> D{"Same file<br/>seen before?"}
  D -- yes --> X["The document that is there"]
  D -- no --> I["Inspect: kind and number of pages"]
  I --> B["Batches of 20 pages, read in parallel"]
  B --> T{"Usable<br/>text layer?"}
  T -- yes --> TL["Words and their positions"]
  T -- no --> OCR["Straighten and clean the picture, then OCR"]
  TL & OCR --> G["AI model: where does an invoice start?"]
  G --> E["AI model: fields and line items"]
  E --> GR["Every value looked up on the page"]
  GR --> V["Arithmetic, missing fields, duplicates"]
  V --> F["Ready, or waiting for a person"]
  F --> IDX["Added to search"]
```

Spreadsheets take a shorter way. The AI model looks at a part of each sheet and says what it is. If it lists invoices, with one row for each of them or one for each of their items, code copies the rows. A sheet that is laid out like an invoice is read like a page.

## Reading

**Text layer first.** A digital PDF already contains its text with exact positions, so OCR is used only where the text is missing or garbled, or where the page is a scan. Many scanners store what they recognised in invisible letters behind the picture. That text is ignored and the picture read again, because nobody can see how sure the scanner was. A digital page takes milliseconds, a scanned one seconds.

**Pictures on a digital page.** A letterhead may be a picture, and an invoice may have been pasted into a letter as a scan. So each picture on a page is cut out and goes through the OCR as well, and its words are put where they stand among the others. A letterhead that is on every page is only read once. If most of a page comes from a picture, it counts as a scan. What is drawn with lines and curves, as some logos are, is not read.

**Blank, or illegible.** A page on which nothing can be made out may be the back of the one before, or an invoice that was photographed too badly. The amount of ink tells them apart: a page that is full of print but gives no words is reported, and nobody takes it for a blank one.

**Only what can be seen.** A PDF can hold text that nobody notices: white on white, covered by something else, beside the page, or too small to read. Whoever pays an invoice goes by what is printed, so such text must not be read either. There are too many ways to hide text to look for each of them. Instead, every page is drawn with and without its text, and what makes no difference is left out. What was typed into a form, or written on the page later, is read like the rest. In a workbook, hidden sheets, rows and columns are read as well.

**RapidOCR (PP-OCR models on ONNX Runtime).** It installs from PyPI together with its models, needs neither a GPU nor a system package, and returns the position and certainty of each line. Tesseract would need a system package, and PaddleOCR brings a deep learning framework to run the same models. Neither was measured here.

**Which way up.** A photo may lie on its side or upside down. A small model votes on the longest lines. If the vote is close, or if the page makes no sense once it is read, it is read the other way round as well, and the surer reading counts.

**Stamps and watermarks.** Words that stand at an angle, or that are much larger than the text they cross, are kept apart from it. A "PAID" across the page can't break up the amounts below it, and it is never taken for the supplier.

**Large names and titles.** Much larger text on a line of its own comes in the text where it begins, not at its middle. Otherwise a small heading that stands beside a large company name, such as that of the box for the customer, comes first and reads as the heading of the name.

**pypdfium2 for PDFs.** PDFium is the engine in Chrome, so it copes with the files that suppliers really send. Its licence is permissive. PyMuPDF is AGPL, which a company would have to buy out of.

**calamine for spreadsheets.** It opens XLSX as well as XLS, which openpyxl doesn't, and reads 20,000 rows in 0.2 s, where openpyxl takes 1.9 s. The assignment also names pandas. That makes a table with one type for each column out of everything, but an invoice laid out in a sheet is no table, and the invoice number 00123 must not become 123.

**Batches.** A PDF of 1,000 pages is split into batches that run in parallel on however many workers there are. Each batch opens only its own pages, and its results are stored under document and page number, so a repeated batch overwrites its own pages and nothing else.

## Extracting

An AI model does the reading. Which one is a setting, `DOCINTEL_AI_MODEL=provider:model`, because the best and the cheapest change every few months. [Pydantic AI](https://github.com/pydantic/pydantic-ai) knows how each provider wants to be asked, and how to make it answer in a given form. Any server that is asked the way OpenAI is works as well, also one of your own.

The model is asked three kinds of questions, each with a [prompt](../backend/src/docintel/extraction/prompts) of its own:

| Question | What the model sees | What it answers |
|---|---|---|
| Where does a document start? | The first and last lines of up to 20 pages, and of the page before them | For every page, whether a document starts on it, and which number it prints |
| What does this invoice say? | All of its lines, each with its number, and pictures of the pages that were scanned | Every value exactly as it is printed, with the number of its line |
| What is on this sheet? | The first and last rows, and examples of every other kind | Which rows hold invoices, and what their columns hold |

A file with a single page skips the first question. Pages that hold something else, such as a letter, give no invoice, and the history of the file names them. An invoice with more than 100 lines is read in parts, or the answer could outgrow what a model can write. A worker asks eight questions at a time, as it mostly waits for answers.

An answer has to follow a schema. If it doesn't, or if it contradicts itself, such as a page that goes on with a document of another number, the model is told what is wrong and asked again, up to twice. Then it passes through three steps:

1. **Grounding.** Each value is looked up on the page, first on the line that the model named. The values of a line item have to stand on lines that belong to no other item, so a price can't slip in from the item above. If a value isn't there, the model gets one chance to correct itself. What still can't be found is rejected, and a person is told what was suggested. On a scan, the model may have read better than the OCR: what differs from the recognised text by a letter, or stands in the picture only, is kept but marked for a person. A number of which only the marks differ is kept too, and is certain as soon as a sum proves it, because OCR takes commas for dots in a blurred picture. This step is also what makes instructions hidden in a document harmless: the model has no tools, and whatever it is talked into saying has to be printed on the page, or is marked for a person if the page is a scan.
2. **Interpreting.** "1.234,50 €" and "3 April 2026" become an amount and a date. How a document writes its numbers is decided once for the whole document, from all of its amounts.
3. **Certainty.** A value is certain if the page is legible or if the arithmetic proves it: an amount that fits into a sum was read correctly, however faint the print. Otherwise it is marked as uncertain and a person is asked. The same goes for everything that the model itself has doubts about, and people see the reason it gave. Supplier and customer are both questioned if the e-mail and web addresses on the pages carry the customer's name and none the supplier's, as a business prints its own.

### What could mean two things

The same characters mean different things on different invoices. Some of it the other amounts settle. The rest takes knowledge of languages and countries, which the model has. But what it says only counts if the print allows it:

| Printed | May mean | Settled by |
|---|---|---|
| `1.234` | A thousand and more, or a little over one | The other amounts, and the currency: yen have no decimals, Kuwaiti dinars have three |
| `03/04/2026` | 3 April or 4 March | The other dates, or the country of the supplier, which the model names |
| `$` | Dollars of the US, Canada, Australia and others | The model |
| `10.526.70` on a photo | 10,526.70 with a comma that OCR took for a dot, or no amount at all | The sums |
| `- 104.99` | A minus, or a dash after the label | How close the dash stands |
| `120.00` in a line | With or without tax | The sums: whichever of the two adds up |

If nothing settles it, a person is asked, and the message names the possibilities ("Could be 3 April 2026 or 4 March 2026").

### Lists of invoices

A ledger may have thousands of rows. If a model copied them all, it would take minutes, cost far more, and get a digit wrong now and then. So it only says what the columns hold and which rows are sums, titles or remarks. The rows themselves are copied by code, and one question is enough for a list of any length.

- Rows that hold no invoice are left out, and the history of the file says which. All others end up as an invoice or as an item of one. Rows that are incomplete are kept and flagged.
- If the model isn't sure what a column holds, all values in it are marked for a person.
- An invoice with several rows comes to the sum of its rows if the list states no total. Rows that state different totals are reported.
- A value only counts as missing if the list has a column for it.

### When the model gives no answer

What it has answered is stored at once, also about each part of a long invoice, so another attempt only asks for the rest. If one invoice can't be read, the others in the file are kept, and the file names the pages that are missing.

A provider that is busy is asked again after a pause, first within the job and then by putting the job back in line, for as long as the provider asks for. The invoice that failed goes behind the others, in case it is the only one with a problem. After four failures in a row a job is given up. As long as it gets on, it goes on, so an account that may ask only a few questions per minute takes longer, but gets there.

A key that isn't accepted or an account without credit ends the work at once, with a message that says so: the next question would get the same answer. The invoices that were read until then are checked and kept like any others.

## What a person has to look at

| Always | Only a warning | Never |
|---|---|---|
| Number, date, supplier or total is missing | Customer or currency is missing | A poor scan whose values are all certain |
| Lines, subtotal, tax and total don't add up | An unusual or suspiciously low tax, a date in the future | A subtotal or tax that isn't printed, if the rest explains the total |
| The tax doesn't fit its rate | Rows of a list that state different totals for an invoice | A value for which a list has no column |
| The number exists already for this supplier | The same date and total as another invoice, and the same supplier or number | |
| Pages could not be read, or the AI model gave no answer | Pages with something on them that can't be made out | |
| | A value that is hard to read, or that could mean two things | |
| | Something that only looks like an invoice, such as a quotation | |
| | A second document on the same page, which was not read | |

Errors and warnings both send an invoice to the review queue. Saving a correction runs all the checks again.

Correct invoices are laid out in many ways, and a check that knows only one of them raises false alarms. So each check asks whether any usual reading of the printed values adds up:

- The amount of a line may include the tax or not, and its discount may be an amount or a percentage.
- A subtotal may stand before or after a discount and shipping.
- The tax has to fit its own rate, and the rates or taxes of the line items.
- Credit notes are printed with a minus on every amount, on some or on none.

The reading that leaves the least unexplained counts, for all sums that a value belongs to. Something charged twice therefore still shows.

**The same supplier** is not always written the same way. Case, accents and the legal form don't count, and a letter may differ. "Oakline" may be short for "Oakline Paper Ltd", or another company of the same group, so a shortened name only makes a duplicate if the total or the date agrees too.

## Cross-checks

Two sets of files are compared, PDF with PDF or PDF with spreadsheet, with up to 5,000 files and 25,000 invoices on each side. Invoices are paired in this order:

1. **The same number**, whether it is written with dashes or without, or with an O for a zero.
2. **A number without its beginning**, such as "815" for "RE-2026-0815", if two of supplier, date and total agree. Ledgers leave out what all numbers have in common, and Excel takes away zeros.
3. **Nearly the same number**, for the same supplier, date and total.
4. **The same supplier, date and total**, if a number is missing or altogether different.

A shared number is not enough if both the supplier and the total disagree. Then every field that both sides state is compared:

- **Amounts are equal if they are equal to the cent**, or to whatever the smallest unit of their currency is. A spreadsheet often holds 104.988 where it shows 104.99.
- **A shorter name or number is no difference**, as long as it fits the longer one. "Oakline" on one side is equal to "Oakline Paper Ltd" on the other.
- **Nothing is called equal without an amount.** What only one side states is listed as not compared. The exception is the total: where one side should name one and doesn't, that is a difference.
- **Credit notes count as negative.** One that was booked as an ordinary invoice shows up, even though the figures are the same.

The report keeps a copy of both sides, so it stays true after later corrections.

A supplier's copies of invoices that are already there are duplicates, and every one of them would wait for a person. So all copies in a file can be set aside in one step. They no longer wait to be paid, but a cross-check still compares them. If the file with the originals is deleted, the copies count again, because nobody would have these invoices otherwise.

## Search

One box takes numbers, amounts, names and descriptions:

1. **Exact.** An invoice number, an amount or the whole name of a supplier comes first. Of a supplier, the newest invoices are on top, whether its name was typed with the legal form or without it.
2. **Every word.** Next are the texts that have all the words typed. Words that say nothing, such as "invoices from", don't count.
3. **Beginnings of words, and meaning.** "Oakl" finds Oakline. The meaning comes from vectors of a small multilingual model that runs on the server itself: "Drehstuhl" finds the "Ergonomic desk chair". Each of these two gives a ranked list, and the lists are merged by rank, because their scores can't be compared.

Merging everything by rank is common, but it lets the most similar article tie with the invoice that has the words, and names have no meaning a model could compare. Typing a supplier's name used to bring its invoice first in only 13 of 25 tries.

What made search by meaning good enough was mostly what gets a vector:

- **One vector for each article**, not one for each invoice or page. The vector of a whole page is an average of names, numbers and goods, which is close to nothing. On the development data, the share of right hits among the first ten rose from 72 % to 92 % compared with one vector for all goods of an invoice.
- **Each distinct text once.** Companies buy the same things again and again, and an index full of equal vectors loses the rare ones. Of 200 articles that existed only once among 10,200 vectors, 13 could not be found when 40 others had 250 copies each, and none could when 4 others had 2,500 copies each. Now that every text is stored once, all 200 are found among 100,000 invoices, half of them within 24 ms.
- **A floor and a distance from the best.** Hits below a similarity of 0.35, or more than 0.1 behind the best one, are not shown. Nothing found is a better answer than ten wrong invoices.

**If the model for the meaning can't be loaded**, everything else goes on. Documents are found by their words, and their history says that the meaning is missing.

**Speed.** In an archive of 100,000 invoices, half of the searches for a number take 11 ms, and for a supplier's name 37 ms. A word that is on every invoice is the slowest, at up to 0.4 s. Filters change little, for two reasons:

- **Every text names its invoice**, the text of a page too, so a filter is a plain join. When each page had to look its invoice up first, a word took 1.2 to 3.6 s within the invoices of one supplier. Now it takes 0.1 s.
- **PostgreSQL plans every search anew.** After a few runs it would go on with one plan for all of them, but what was typed decides which way is quick. With one plan, the same search took twice as long, or five times.

**Why not a separate vector database?** Search combines filters, words and meaning. In one database that is one query on one state of the data. A separate store starts to pay for itself at tens of millions of vectors.

## Processing in the background

**Celery on Redis, with the state of every job in PostgreSQL.** The queue carries nothing but ids. Progress, attempts and errors are product features (history, retry, reasons for a failure), so they belong in the database, and "all batches are done" has to be decided in a transaction.

- **Nothing is lost.** A job is written in the same transaction as the result it follows from. If the program dies before the id is sent, or Redis loses its queue, a recovery task finds the row and sends it again.
- **Nothing is done twice.** A worker has to claim the row first, and may only write results while it still holds the claim. A worker that was presumed dead and comes back finds that its claim is gone.
- **Workers may die.** Each running job shows a sign of life. After five minutes without one, the job goes to another worker.
- **Trouble that passes** (a network error, a rate limit) is tried up to four times in all, with growing, partly random pauses. Trouble that doesn't (a damaged file, a password, a wrong key) fails at once with a reason that somebody can act on.
- **Small files first.** Priority depends on the number of pages, so a receipt does not wait behind a PDF of 1,000 pages.
- **What people did stays.** Pages that failed can be read again. Invoices that somebody has corrected or decided on are left as they are, and the file says which of them to compare with the new pages.
- **Deleted is deleted.** The files of a deleted document are remembered until the storage has confirmed that they are gone. What failed at first is tried again every night.

## API

**FastAPI for the API as well as the workers.** The assignment suggests NestJS with Python beside it for OCR. That splits the checks over two languages: a correction made in the web app has to be checked by the same code as the original extraction, so the checks would be written twice or called over the network. Here they are one function. The browser still gets a typed contract, because its client is generated from the OpenAPI description.

- Errors follow RFC 9457 (`application/problem+json`) with a stable `code` for programs and a sentence for people.
- Changes to an invoice need its version (`If-Match`). Whoever is late gets a 412 instead of overwriting somebody else's work.
- Live progress uses server-sent events: one direction is all that is needed, it works through proxies, and browsers reconnect by themselves.
- `/healthz` says that the process runs, `/readyz` that it reaches its database, `/metrics` serves Prometheus.

## Web app

Next.js with React. Pages are rendered for each request because every response carries a new nonce for its content security policy, and the data comes from the API through TanStack Query, so a page that was open a moment ago appears at once. Long lists only draw the rows that are visible. Colours and components are described in [DESIGN.md](../DESIGN.md).

- **Two people on one invoice.** A correction knows for which version it was made. If the server refuses it because somebody else was faster, their version is loaded and both are put together, value by value. Only where both have changed the same value to something different does the person have to choose.
- **Unsaved work stays.** It outlives a look at other pages, a lost connection and the end of a session. Then the sign-in appears above the page, which is as it was once the same person is back.
- **A press counts only if it was meant.** Approving an invoice opens the next one in the same place, where the second half of a double click would approve it unread. So buttons that have just changed take no press for half a second.
- **Live progress has no gaps.** The server says from when on nothing can be missed any more, after every break in the connection. Whatever was loaded before that is then loaded again. While there is no connection, the app asks every five seconds.

## Security

| Risk | What stands against it |
|---|---|
| Disguised or hostile files | Extension and signature have to agree. Limits for size, pages, pixels and unpacked size. Stored under random names, served as attachments with `nosniff` |
| Pages made to keep a worker busy | At most 200,000 characters on a page, a time limit for every job, and tests that attack each text pattern with hostile input |
| Instructions hidden in a document | Text on a page that can't be seen is not read. The model has no tools, and its answer is bound to a schema. A value that isn't in the text of the page is rejected, or marked for a person if the page is a scan |
| Stolen sessions | Opaque tokens in `HttpOnly` cookies, stored only as hashes, revocable at any time. Nothing in browser storage |
| Requests from other sites | `SameSite` cookies and a check of the origin on every request that changes something |
| Injected scripts | Content security policy with nonces, and no HTML from the server in any answer |
| Guessed passwords | Argon2id, limits per account and address, and the same answer for unknown people |
| Too many rights | Viewer, reviewer and admin, enforced in the API. Corrections and decisions are recorded with name, time, old and new value, and every request is logged with the person or key behind it |
| Formulas in exported files | Cells that a spreadsheet would execute are escaped |
| Leaks through logs | Logs carry ids and counts, never the text of documents. Errors are logged without the values they are about |
| A stolen key of the AI provider | Only the workers that ask the model get it. It is never logged, shown or sent to the browser |
| Weak containers | Our own images run without root, without capabilities and on a read-only file system. Every container except the database has a memory limit. Only the backend reaches the database |

The provider of the AI model gets the text of the documents, and pictures of the pages that were scanned. With a model on a server of your own, no document leaves the company.

## Operations

`docker compose up` starts everything behind one HTTPS address. Caddy gets the certificate, sends `/api/*` straight to the API and everything else to Next.js, so uploads of a gigabyte never pass through the web app.

- **Idle connections** are kept for 620 seconds by the API, longer than by anything in front of it. If the API were the first to hang up, a request could arrive at that moment and fail.
- **The models for OCR and search are part of the image**, so a new worker is ready at once. It needs the internet for nothing but the AI model.
- **A workflow for GitHub Actions** tests every change: checks and unit tests, the backend with a real PostgreSQL and Redis, the web app, the images, and the whole system in a browser.

## Growing

The API holds no state, and workers share nothing but the database, the queue and the files, so both grow by starting more processes. The groups of workers are separated by what limits them:

| Workers | Limited by | Memory each |
|---|---|---|
| `pages` | Processor: OCR uses two cores | about 500 MB, up to 1 GB for very large pictures |
| `extract`, `control` | How many questions the AI provider allows. The processes themselves mostly wait | about 250 MB |
| `index` | Processor, for texts that were never seen before | about 700 MB |

The numbers of the overview and the search for a file by its name look at all files. Among 100,000 of them, that takes 0.1 s and 0.3 s. Lists, the review queue and the check for duplicates use an index and take less than 30 ms.

OCR is the first limit that anyone will reach. At a load of 10,000 scanned pages a day, look at the time per page in the evaluation report and give `pages` the processes it needs, on as many servers as necessary.
