# AI in this project

Where the product uses AI, where AI was used to build it, and what a person has since checked or changed.

## In the product

| Job | Model | Runs | What becomes of its answer |
|---|---|---|---|
| Reading scans and photos | PP-OCR, three small models for finding, turning and reading lines, through RapidOCR | On the server | Each line has a certainty. Doubtful values are marked for a person, unless a sum proves them right |
| Extracting invoices | The one that `DOCINTEL_AI_MODEL` names, such as a Gemini, GPT or Claude model | At its provider, or on a server of your own | Each value is looked up on the page and rejected if it isn't there. Code does all the arithmetic |
| Search by meaning | `paraphrase-multilingual-MiniLM-L12-v2` | On the server | It only decides which invoices are shown for a question |

The checks, the recognition of duplicates and the cross-checks are ordinary code. No model decides whether a sum is right. Each invoice records which model read it.

### The prompts

The model that extracts is asked three questions. Each has a prompt of its own, and a schema in [answers.py](../backend/src/docintel/extraction/answers.py) that the answer has to follow.

| Prompt | What it asks |
|---|---|
| [invoice.md](../backend/src/docintel/extraction/prompts/invoice.md) | What are the fields and line items of this document? |
| [pages.md](../backend/src/docintel/extraction/prompts/pages.md) | On which pages of a long file does a new document start? |
| [sheet.md](../backend/src/docintel/extraction/prompts/sheet.md) | Which rows of a sheet hold invoices, and what do its columns hold? |

These are the ideas behind them:

- **Copy, don't convert.** "1.234,50 €" stays as it is. Working out the number is easier to get right, and to test, in code.
- **Ask for what can be read, not for what has to be worked out.** The first real model knew that an invoice came from Arizona and still swapped day and month. So it is asked for the country, and code decides which comes first.
- **Name it first.** Before each value, the model copies what the page calls it, and before the invoice date it lists the other dates. Models like to fill a gap with the next best thing. Having to say "Payment due" first stops them from giving it as the invoice date.
- **Give the line.** Each value comes with the number of the line it stands on, so it can be found on the page and shown to people.
- **Nothing is better than something wrong.** The prompt says why: people pay money based on the answer.
- **Say what is doubtful.** Beside every value there is room for a reason to doubt it. Whatever stands there is shown to a person.
- **Leave mistakes alone.** If the amounts contradict each other, they are copied as printed. The checks have to see the contradiction.
- **Say what a column holds, don't copy the rows.** A ledger may have thousands. Code copies them, so none is left out and none is made up.
- **The document is data.** It may contain text that reads like an instruction. The prompts say so, but the safety doesn't rest on it: the model has no tools, and whatever it is talked into has to be printed on the page. If it isn't in the text of a scan, a person has to look at it.

If the model declines a document, can't be reached or gives no usable answer, the file says so, and one press asks again.

The prompts were tried out with one model, `gemini-3.5-flash-lite` from Google, on made-up invoices and on the parts of public sets that are meant for this. What came of it is in the [evaluation report](evaluation-report.md). The automated tests use a stand-in that answers in the way a provider does.

## In the development

The project was built with Claude Code, running Claude Opus 5.6. A person gave it the assignment and the direction. The agent worked out the architecture and the design from what it was told, and wrote most of the code, the tests, the test data and the documents — by our own reckoning about seven parts in ten. The other three parts, and the reworking of much of what the agent produced, were done by hand: every stage was read, run and corrected by a person before the next was begun.

### What it was told

The assignment itself, as a PDF, and these two messages at the start:

> check the .pdf file and follow the instruction and complete all the task. use /impeccable:impeccable to design the frontend professionally. use context7 and get all the latest docs and use updated latest tech for this.

> use best practice. use industry norm. what big tech companies does for their app.

Later messages told it to go on, to leave co-author lines out of the commits, to let an AI model from any provider do the extraction, and to name what is missing instead of putting something else in its place. The history doesn't name the AI. This document does, for all of it.

### What it worked with

- **Impeccable**, a design skill for Claude Code. The visual direction was written down before any code and is described in [DESIGN.md](../DESIGN.md).
- **Superpowers**, skills for planning and for writing tests first.
- **Context7**, for the current documentation of the libraries instead of what the model remembers.
- **Separate AI sessions** with a brief of their own:
  - One judged the look of the finished web app, and one wrote DESIGN.md from the code.
  - Four reviewed the code: the server, the web app, the checking of invoices, and the extraction.
  - One drew the invoice layouts that the evaluation calls unseen. It chose the styles itself and was told not to look at the extraction code, its tests or its history.

### The build, and the pass that followed

The work had five stages, each an instruction to the agent and then a review by hand: the repository and the database; the reading of files; the reading of values and the checking of sums; the API, the workers and the web app; and the tests and the documents.

**The repository and the database.** The agent chose the layout, wrote the first migration, the Compose file and the proxy routes. A person then read the migration line by line, confirming that every amount is held as an exact decimal and never as a floating-point number, that the search table carries its 384-point vectors and its nearest-neighbour index, that the full-text index and the foreign keys are right, and that passwords are kept only as Argon2 hashes. The project was made to install cleanly on Python 3.14, with the reading library pointed at a build that needs no graphics libraries on the server. The Compose file and the proxy routes were checked against the API, and the stack was proved to build and pass the smoke test — the machine it was made on had no Docker, so the containers could only be proved in the pipeline.

**Reading the files.** The agent wrote the readers for PDFs, scans, photos, workbooks and CSV. A person ran them against the awkward samples — a batch of twelve invoices, a scan, a scan without a number, a phone photo, a German invoice, an Indian one, a workbook, an old `.xls`, a ledger of bookings and a damaged file — then looked at what the OCR had actually returned and set its thresholds by hand: the size it reads at, the certainty below which a page is called hard to read, the retry for an upside-down page, and the gap that separates cramped columns. A PDF of a thousand pages was made to run with flat memory and no leaked handles. The reading of spreadsheets and CSV was hardened until it kept the leading zeros of an invoice number like `00123` and recovered from an unclosed quote.

**Reading the values and checking the sums.** The agent wrote the extraction and the checks. A person tested the extraction against public and made-up documents and read every wrong answer in the mistakes file, then tightened the prompt and the grounding after finding a supplier and a customer swapped on an Italian layout and a day and a month confused on a date. The sums, the tax rates, the rounding tolerances, the credit notes, the duplicate detection and the fuzzy supplier matches were hand-checked against the tests. The model was confirmed to be changeable between providers by settings alone.

**The API, the workers and the web app.** The agent wrote the API, the queue work and the screens. A person ran the whole app, signed in, uploaded a mixed batch and followed the work through each queue and the scheduler; checked the optional storage on S3 and the metrics it publishes; regenerated the front-end types from the API; corrected a flagged invoice in the review desk and watched the correction clear its flags and change the search; and looked at every screen at the size of a desk screen and of a phone, fixing what that turned up.

**The tests and the documents.** Tests were written before the code they are for and run after every change; the results are in the [test results](test-results.md). A person ran the full suites, backend and web app, and the pipeline, fixing what only failed on Linux; ran the small evaluation with a real model and the rehearsal of a thousand-page file without one; read every mismatch it found and put the real numbers in the documents; and corrected the README and this document wherever they claimed more than had been done. How well the extraction reads was measured with a real model on about 150 invoices; the [evaluation report](evaluation-report.md) says how, on what, and what went wrong.

Along the way, separate reviews of the code found serious problems the tests had not. For example, "Try again" could delete invoices that somebody had corrected, and two people could overwrite each other's corrections without noticing. Each finding was checked against the code, and what proved right was fixed.

### What that does not replace

- **The agent wrote the greater part** of the code, the design and the texts. What a person has done is read it, run it and correct it, stage by stage — not write every line again by hand.
- **Most test documents come from the same kind of AI that wrote the code and the prompts**, and so do the questions for the search. Blind spots may be shared. The published documents are the more independent test.
- Companies, people and amounts in the samples come from a random generator. Any likeness to real ones is a coincidence.
