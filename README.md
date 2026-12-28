# AI Doc System

AI Doc System reads invoices, receipts and ledgers, checks what they say, compares them with each other, and asks a person only where something is wrong or unclear. It takes PDF, JPG, PNG, TIFF, XLSX, XLS and CSV files, from a photographed till receipt to a PDF of 1,000 pages.

- **Reads** digital PDFs directly and scans or photos with OCR. A file may hold many invoices, a workbook many sheets.
- **Extracts** number, date, supplier, customer, currency, subtotal, discount, shipping, tax, total and line items with an AI model, from whichever provider you choose. Every value is looked up on the page and points at its place there. What can't be found is left empty and reported, never guessed. Only on a scan, where the OCR may have missed it, is it kept, and marked for a person to compare with the picture.
- **Checks** missing values, every sum, and duplicates. Whatever is wrong or hard to read goes to a review queue, where it can be corrected beside the page.
- **Compares** PDFs with PDFs and PDFs with Excel or CSV ledgers, and lists what is missing or different.
- **Finds** invoices by number, amount, words or meaning.

## How well it works

<!-- begin: summary -->

| What was read | Invoices | Fields right | Everything right |
|---|---:|---:|---:|
| Published scans of invoices | 26 | 98.3 % | 88.5 % |
| Published pictures of made-up invoices | 10 | 98.5 % | 90 % |
| Published photos of till receipts | 20 | 93.2 % | 90 % |
| Layouts kept aside until the measurement, digital PDF | 18 | 95.1 % | 83.3 % |
| The same layouts, scanned | 12 | 100 % | 83.3 % |
| The same layouts, badly photographed | 6 | 95.8 % | 66.7 % |
| Rows of ledgers: XLSX, XLS, CSV | 520 | 100 % | 100 % |

| What else was measured | Result |
|---|---:|
| Invoices with something wrong that were sent to a person | 92.3 % of 26 |
| The same for rows of ledgers | 100 % of 552 |
| Healthy files processed | 100 % of 100 |
| Healthy files that failed | 0 % |
| Broken or unrelated files handled as intended | 15 of 15 |
| Time for one digital page, one scanned page, one bad photo | 3.1 s, 10.0 s, 13 s |
| Planted differences found, PDF or scan against another file | 100 % of 14, 0 false alarms |
| Planted differences found, one ledger against another | 100 % of 2,093, 0 false alarms |
| Searches with the right invoice first | 115 of 125 |

<!-- end: summary -->

How it is measured, on what data, and what went wrong is in the [evaluation report](docs/evaluation-report.md).

How long everything but the AI model takes is known already: 1 min 19 s for a PDF of 1,014 pages, for example. The [test results](docs/test-results.md#how-long-it-takes-without-the-ai-model) have more.

## Start it

### Give it an AI model

An AI model reads the documents. It can come from any provider, and all it takes is a key and two lines in a file.

1. Get a key from one of them:

   | Provider | Where the key comes from | A model, for example |
   |---|---|---|
   | Google Gemini | <https://aistudio.google.com/api-keys> | `google:gemini-3.5-flash-lite` |
   | OpenAI | <https://platform.openai.com/api-keys> | `openai:gpt-6-luna` |
   | Anthropic | <https://platform.claude.com/keys/api-keys> | `anthropic:claude-haiku-5-5` |
   | Mistral | <https://console.mistral.ai/api-keys> | `mistral:mistral-small-latest` |
   | OpenRouter, which passes questions on to most others | <https://openrouter.ai/keys> | `openrouter:google/gemini-3.5-flash-lite` |

2. Copy `.env.example` to `.env`, in this folder, and fill in the model and the key:

   ```sh
   DOCINTEL_AI_MODEL=google:gemini-3.5-flash-lite
   DOCINTEL_AI_API_KEY=your-key
   ```

3. Start the app, or start it again. Without a model it runs as well, but it finds no invoices, and every file says what is missing.

**What leaves your computer.** The text of every document goes to the provider, together with pictures of the pages that were scanned. What the provider may do with them depends on its terms and on your account. Free accounts often pay with their data.

**A model of your own.** Any server that is asked the way OpenAI is will do, such as Ollama or vLLM. Then nothing leaves your network. With Docker, write `host.docker.internal` instead of `localhost`:

```sh
DOCINTEL_AI_MODEL=openai-compatible:the-name-of-the-model
DOCINTEL_AI_BASE_URL=http://localhost:11434/v1
```

The model has to support tool calls, should understand pictures, and needs room for about 32,000 tokens. Ollama gives it 4,096 on graphics cards with less than 24 GB, and leaves out what does not fit. Setting `OLLAMA_CONTEXT_LENGTH=32000` for Ollama changes that.

**An account with a low limit** may refuse several questions at once. `DOCINTEL_AI_REQUESTS_AT_ONCE=1` helps against that.

### With Docker

```sh
cp .env.example .env            # unless you have it already. Set POSTGRES_PASSWORD in it
docker compose up --build --detach
docker compose exec api docintel create-user you@example.com --name "Your Name" --role admin
```

Then open <https://localhost>. The certificate is signed by the server itself until `SITE_ADDRESS` in `.env` is a public name, so the browser warns once.

To see whether everything works together, let a script sign in, send an invoice and find it again:

```sh
SMOKE_EMAIL=you@example.com SMOKE_PASSWORD=... python3 scripts/smoke_test.py https://localhost --insecure
```

### Without Docker

Needs [uv](https://docs.astral.sh/uv/), Node 24, [pnpm](https://pnpm.io) and a `redis-server` on the path. PostgreSQL with pgvector comes with the Python packages.

```sh
cd backend && uv sync && cd ..
cd frontend && pnpm install && cd ..
uv run --project backend python scripts/dev.py
```

When everything runs, the script prints the address, three accounts (admin, reviewer, viewer) and a key for [other programs](#the-api). The first start downloads the language model for the search, about 240 MB. On Windows, unpack a [build of Redis](https://github.com/redis-windows/redis-windows/releases) into `.local/redis`.

On Linux, the PostgreSQL from the Python packages crashes on some processors, such as the AMD EPYC 7763, because its pgvector uses instructions that they lack. `.local/dev/postgres/log` then says "Illegal instruction". Start the database in a container instead:

```sh
docker run --detach --name docintel-db --publish 127.0.0.1:5432:5432 --env POSTGRES_USER=docintel --env POSTGRES_PASSWORD=choose-one pgvector/pgvector:1.0.0-pg18-trixie
export DOCINTEL_DATABASE_URL=postgresql+psycopg://docintel:choose-one@127.0.0.1:5432/docintel
```

The tests take the same address as `DOCINTEL_TEST_DATABASE_URL`.

### Try it

Drop the files from [samples/](samples) into the inbox. Everything in them is made up. There is one of each kind the system has to cope with:

| File | What to look at |
|---|---|
| `single-invoice.pdf` | The simplest case, one invoice. A good first try of a new AI model |
| `invoice-batch.pdf` | Twelve invoices in one file, three with sums that don't add up |
| `scanned-invoice.pdf`, `scan-without-number.tiff`, `photo-of-receipt.jpg` | Scans, one with a wrong total and one without a number, and a bad photo |
| `rechnung.pdf`, `gst-invoice.png` | A German invoice with "1.234,56 €", and an Indian one with two taxes |
| `invoice-batch.pdf` and `purchase-ledger.xlsx` | Compare these under *Cross-check*: a PDF against a ledger. A side can also be all files with a word in their name |
| `invoice-batch.pdf` and `supplier-copies.pdf` | The same, a PDF against a PDF. The copies are recognised as duplicates. One press compares both files, another sets all copies aside |
| `sent-twice.pdf` | An invoice that came before |
| `damaged.pdf` | A file that can't be opened, and what people are told about it |
| `bookings.csv`, `old-books.xls` | Ledgers with one invoice in each row |

## How it is built

| Part | Made with | Why |
|---|---|---|
| Web app | Next.js 16, React 19, Tailwind 4, TanStack Query | Typed client generated from the API |
| API | FastAPI | The same code checks an extraction and a correction |
| Background work | Celery on Redis, with every job recorded in PostgreSQL | A lost queue or a dead worker loses nothing |
| Reading | PDFium, RapidOCR, OpenCV, calamine | Runs on a processor, no GPU or system packages |
| Extraction | An AI model of any provider, through Pydantic AI | The model copies what is printed, code checks it and calculates |
| Data and search | PostgreSQL 18 with pgvector | Filters, words and meaning in one query |

The assignment suggests NestJS with Python for OCR. Why this is Python throughout, and the reasons for every other choice, are in the [design document](docs/architecture.md), together with the diagrams.

```
backend/     API, workers, extraction, checks   src/docintel, tests, evaluation
frontend/    web app                            src, tests, e2e
deploy/      reverse proxy
docs/        design, database, evaluation, test results, AI disclosure
samples/     files to try it with
scripts/     start without Docker, run the tests, smoke test
```

## What was asked for, and where it is

| Asked for | Where |
|---|---|
| Document processing: PDF, images, Excel, CSV | [pipeline/](backend/src/docintel/pipeline) and [processing/](backend/src/docintel/processing) |
| AI extraction | [extraction/](backend/src/docintel/extraction), with the [prompts](backend/src/docintel/extraction/prompts) |
| Validation and review flags | [domain/validation.py](backend/src/docintel/domain/validation.py) |
| Cross-verification, PDF–PDF and PDF–Excel | [domain/reconcile.py](backend/src/docintel/domain/reconcile.py) |
| REST API | [api/](backend/src/docintel/api), described at `/docs` of a running server |
| Database and search | [db/](backend/src/docintel/db) and [database-schema.md](docs/database-schema.md) |
| Web app | [frontend/](frontend/src) and [DESIGN.md](DESIGN.md) |
| Architecture diagram | [architecture.md](docs/architecture.md) |
| Tests and their results | [backend/tests](backend/tests), [frontend/e2e](frontend/e2e) and [test-results.md](docs/test-results.md) |
| Evaluation with measured numbers | [evaluation-report.md](docs/evaluation-report.md), a small measurement |
| Walkthrough of the running app | Not recorded yet |
| AI prompts and disclosure | [ai-disclosure.md](docs/ai-disclosure.md) |

## The API

Other systems use the same API as the web app, with a key:

```sh
docker compose exec api docintel create-key "Accounting" --role reviewer

curl https://ai-doc-system.example.com/v1/documents -H "Authorization: Bearer $KEY" -F files=@invoice.pdf
curl https://ai-doc-system.example.com/v1/documents/$ID/records -H "Authorization: Bearer $KEY"
```

Without Docker, the start script prints a key, and the address is `http://127.0.0.1:8000`. At `/docs` below either address, everything can be tried in the browser.

| Path | For |
|---|---|
| `POST /v1/documents` | Uploading up to 100 files at once |
| `GET /v1/documents/{id}` | Status and progress, or `GET /v1/events` to be told |
| `GET /v1/documents/{id}/records` | The invoices in a file |
| `PATCH /v1/records/{id}`, `POST /v1/records/{id}/decision` | Correcting, approving, setting aside |
| `POST /v1/documents/{id}/reprocess`, `POST /v1/jobs/{id}/retry` | Trying again |
| `POST /v1/documents/{id}/copies` | Setting all copies in a file aside, or opening them again |
| `GET /v1/search` | Searching, with filters |
| `POST /v1/comparisons` | Comparing two sets of files, up to 5,000 on each side |

## Settings

Every setting is an environment variable with the prefix `DOCINTEL_`, and can be written into `.env` instead. These are the ones most likely to matter. [settings.py](backend/src/docintel/settings.py) has all of them, and [compose.yaml](compose.yaml) says which ones reach the containers.

| Variable | Default | |
|---|---|---|
| `DOCINTEL_AI_MODEL` | | The AI model, as `provider:model` |
| `DOCINTEL_AI_API_KEY` | | The key from this provider |
| `DOCINTEL_AI_BASE_URL` | | The address of a model on a server of your own |
| `DOCINTEL_AI_REQUESTS_AT_ONCE` | 8 | Questions that each worker asks at the same time |
| `DOCINTEL_MAX_UPLOAD_MB` | 250 | For one file. `DOCINTEL_MAX_REQUEST_MB` (1024) is for one upload |
| `DOCINTEL_MAX_PAGES` | 5000 | |
| `DOCINTEL_OCR_THREADS` | 2 | Processor cores for each worker that reads pages |
| `DOCINTEL_S3_BUCKET` | | Keeps files in S3 or a compatible store instead of on disk |
| `DOCINTEL_REQUESTS_PER_MINUTE` | 600 | For each person or key |

In Docker, `PAGE_WORKERS`, `INVOICE_WORKERS` and `SEARCH_WORKERS` in `.env` say how many processes do each kind of work.

## Tests

No test asks a real AI model, so they cost nothing. A stand-in gives prepared answers.

```sh
bash scripts/test_backend.sh        # checks and unit tests, no services needed
bash scripts/test_backend.sh all    # and everything that needs PostgreSQL and Redis

cd frontend
pnpm lint && pnpm types && pnpm test

# The whole system in a browser. It must not be running already.
pnpm exec playwright install chromium    # once, or set BROWSER_CHANNEL to msedge or chrome
API_URL=http://127.0.0.1:8000 pnpm build && pnpm test:e2e
```

To measure again what the evaluation report says, see its [last section](docs/evaluation-report.md#measure-it-yourself).

## What to know before using it

- **How well it reads was measured with one model and about 150 invoices**, as the free access to it allowed no more. The walkthrough has not been recorded yet.
- **Supplier and customer can still be mixed up.** The measurement found it in [one layout](docs/evaluation-report.md#is-a-person-told-when-something-is-wrong), and the cause has been fixed since. A swap for another reason is only noticed if an e-mail or web address on the page carries the customer's name and none the supplier's.
- **The Docker images have only run on GitHub's machines.** There, every change to `main` builds them, starts them with Compose and runs the smoke test above. There was no Docker on the computer this was made on, and no server has run them for longer.
- **One invoice is read on each page.** If there are more, such as receipts that were scanned side by side, the others are named, and a person can type them in.
- **A row of a ledger is only a duplicate within its own ledger.** The same entry in the ledgers of two months isn't reported, as it isn't paid because of that. A cross-check of the two finds it.
- **No handwriting, for certain.** The OCR models are made for print. What only the AI model can make out in the picture is marked for a person to compare.
- **On bad photos single digits can get lost.** They are marked for a person to look at, not filled in.
- **Search by meaning uses a small model** that runs without a GPU. It finds most things in other words or another language, but not all.
- **One company for each installation.** Accounts are made on the command line, and there is no password reset by email.
