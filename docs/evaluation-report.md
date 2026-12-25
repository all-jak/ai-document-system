# Evaluation report

How well the system reads, checks, compares and finds invoices, measured on a running installation.

> **Nothing has been measured yet.** It takes access to an AI model, and there was none when this was written. The documents, their labels and the scripts are ready. [Measure it yourself](#measure-it-yourself) says how to fill the tables below.

<!-- begin: summary -->

*Not measured yet.*

<!-- end: summary -->

## How it is measured

Every file goes the way a person's upload goes. It is sent to the API of a running installation, read by its workers, and what they found is fetched through the API again. That is held against what is known to be on the page. [backend/evaluation/run.py](../backend/evaluation/run.py) does all of this and [report.py](../backend/evaluation/report.py) writes the tables on this page, so no number in them is typed by hand. Every single mistake is listed in `docs/evaluation/mistakes.json`.

<!-- begin: about -->

*Not measured yet.*

<!-- end: about -->

### The documents

<!-- begin: data -->

*Not measured yet.*

<!-- end: data -->

- **Public sets**, with the labels their authors made. Prompts are only tried out on the `train` and `validation` parts. The files counted here are the `test` parts.
  - Scanned invoices from [invoices-donut-data-v1](https://huggingface.co/datasets/katanaml-org/invoices-donut-data-v1) (MIT). Four of them were used once, to choose the size in which the OCR looks at a page.
  - Photos of real till receipts from Indonesia, from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) (CC BY 4.0).
  - Pictures of made-up invoices from [FATURA](https://zenodo.org/records/10371464) (CC BY 4.0, [paper](https://arxiv.org/abs/2311.11856)), five in each of the ten layouts that its authors keep for testing. They are small, at 72 dpi, and their sums are random. So neither line items nor currencies are compared, and nothing is said about what the checks notice.
- **Made-up invoices** in [thirty layouts](../backend/evaluation/layouts), the way suppliers in a dozen countries and seven languages print them. Prompts may be tried out on twenty-four of them. Six are kept aside until the measurement, because whoever changes a prompt until it works on some layouts finds it better than it is.
- **Ledgers and forms.** Workbooks and CSV files with one invoice in each row, and workbooks that look like a printed invoice.

Seven of every sixteen invoices made for this are in order. The others lack one value, or have one sum or tax that is wrong, so it is also known what the checks have to notice. Some are 45 lines long and run over two or three pages.

"Scanned" means 200 dpi, slightly turned, a little blurred, with noise and JPEG compression. "Badly photographed" means 150 dpi, turned by up to 3 degrees, clearly blurred, with little contrast, a shadow over one side and strong compression.

### What counts as right

- An **amount** has to be right to the cent, a **date** to the day. A **number** has to be the same apart from spaces and capitals. A **name** may differ by a letter or two, or by "Ltd" and "Limited".
- A value that isn't on the page has to stay empty. If something was filled in, it counts as **invented**. If the page has a value and the field is empty, it was **missed**.
- A **line item** is right if its quantity, price and amount are right and its description is nearly the same. The share given is the F1 score, so lines that were made up count against it just like lines that were overlooked.
- **All right** means every field and every line of an invoice. The range behind it is where the true share lies with 95 % certainty, given how few invoices there are.
- Of **till receipts**, the names and amounts of the items are compared, and the sums, not the counts. Their labels list the options of an item, such as the pearls in a tea, below the item. An option counts as a line of its own if the printed sum contains its price.

## Reading invoices

<!-- begin: accuracy -->

*Not measured yet.*

<!-- end: accuracy -->

### By layout

Invoices of which everything was right. First the layouts that were kept aside:

<!-- begin: unseen-layouts -->

*Not measured yet.*

<!-- end: unseen-layouts -->

And the others:

<!-- begin: known-layouts -->

*Not measured yet.*

<!-- end: known-layouts -->

### By field

<!-- begin: fields -->

*Not measured yet.*

<!-- end: fields -->

### Recognising the letters

How many words the OCR got right letter for letter. The AI model is shown the picture of a scan as well, so it can still notice a misread digit.

<!-- begin: reading -->

*Not measured yet.*

<!-- end: reading -->

## Is a person told when something is wrong?

Nobody can expect every invoice to be read without a mistake. What matters more is that a mistake doesn't pass in silence. An invoice counts as "wrong" here if anything was misread, or if the printed invoice itself lacks something or doesn't add up. The column to look at is **wrong, passed**: these are the invoices that would be paid as they are.

<!-- begin: looks -->

*Not measured yet.*

<!-- end: looks -->

The photos of receipts are missing from this table, because their labels don't say what is wrong with the receipt itself.

### What the checks notice

How often a flaw of the printed invoice was named exactly, and how often the invoice was sent to a person at all.

<!-- begin: problems -->

*Not measured yet.*

<!-- end: problems -->

## Success and failure

<!-- begin: success -->

*Not measured yet.*

<!-- end: success -->

These are the files that should not stop the system, or be mistaken for an invoice:

<!-- begin: broken -->

*Not measured yet.*

<!-- end: broken -->

## How long it takes

One file at a time, from the start of the upload until the answer says it is ready. "Searchable" comes a moment later, because the search index is filled last.

<!-- begin: times -->

*Not measured yet.*

<!-- end: times -->

Many files at once. One computer runs everything at the same time: API, database, queue, one process for reading pages, one for asking the AI model and one for the search index.

<!-- begin: throughput -->

*Not measured yet.*

<!-- end: throughput -->

Answers of the API, with all of the files above in the database:

<!-- begin: requests -->

*Not measured yet.*

<!-- end: requests -->

## Comparing files

Each pair of files is about the same invoices, but one side was changed on purpose: totals, taxes, dates, numbers, suppliers and lines are altered, invoices left out and others added. What the comparison reports is then held against the list of what was done. A **false alarm** is a difference that nobody planted, such as a mistake in reading.

<!-- begin: comparisons -->

*Not measured yet.*

<!-- end: comparisons -->

### Duplicates

<!-- begin: duplicates -->

*Not measured yet.*

<!-- end: duplicates -->

## Searching

The questions are put to all invoices of the accuracy tests at once. For the last two rows, "right" means that the thing asked for is among the lines of the invoice.

<!-- begin: search -->

*Not measured yet.*

<!-- end: search -->

## What these numbers don't say

- **How well it reads your invoices.** Real letterheads, stamps, handwriting and creases are not part of this. The public sets are the closest thing to it, and they cover one style of invoice and receipts from one country. Before relying on it, measure it with a few hundred of your own.
- **How well another AI model reads.** The numbers belong to the model that is named above. A change of `DOCINTEL_AI_MODEL` asks for a new measurement.
- **How the search does with your questions.** The questions were written by the author of the system, who also chose the point at which a hit counts as related, although on other questions.
- **How fast it is on a server.** One computer does everything, from the database to the OCR, and the AI provider answers as fast as it does that day.

## Measure it yourself

The AI model reads about 1,700 invoices for the whole measurement, which its provider charges for. All of the documents are public or made up. [The README](../README.md#give-it-an-ai-model) says how to set up a model.

Start an installation with an empty database and without a limit on requests, in one terminal:

```sh
cd backend
DOCINTEL_REQUESTS_PER_MINUTE=100000 uv run python ../scripts/dev.py --name evaluation --fresh --no-web
```

Then, in another one:

```sh
cd backend
uv run python -m evaluation.run --machine "What it runs on"
uv run python -m evaluation.report
```

`--only public,broken` measures some parts, and `--seed 50000` uses other invoices.
