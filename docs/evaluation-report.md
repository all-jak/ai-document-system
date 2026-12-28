# Evaluation report

How well the system reads, checks, compares and finds invoices, measured on a running installation.

> **This is the small measurement.** The full one has the AI model read about 1,700 invoices. The model was used through a free access that answers 15 questions a minute and 500 a day, so it read about 150: some of everything, but few of each kind. The rows of ledgers are not among them, because the model only says what the columns hold. How far the true share may lie from the measured one is written beside it. A PDF of 1,000 pages takes twice as many questions as such a day has. It was only timed [without a real model](test-results.md#how-long-it-takes-without-the-ai-model).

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

## How it is measured

Every file goes the way a person's upload goes. It is sent to the API of a running installation, read by its workers, and what they found is fetched through the API again. That is held against what is known to be on the page. [backend/evaluation/run.py](../backend/evaluation/run.py) does all of this and [report.py](../backend/evaluation/report.py) writes the tables on this page, so no number in them is typed by hand. Every single mistake is listed in `docs/evaluation/mistakes.json`.

<!-- begin: about -->

AI model: `gemini-3.5-flash-lite` (10,454 invoices). Computer: Intel Core i5-4570R, 4 cores, 8 GB of memory, Windows 10.

| Part | Measured | Commit | It took |
|---|---:|---:|---:|
| Made | 2026-12-27 22:21 | `320a6dd` | 6 min 10 s |
| Public | 2026-12-27 22:26 | `320a6dd` | 4 min 56 s |
| Volume | 2026-12-27 22:28 | `320a6dd` | 2 min 27 s |
| Search | 2026-12-27 22:28 | `320a6dd` | 10 s |
| Latency | 2026-12-27 22:30 | `320a6dd` | 1 min 57 s |
| Comparisons | 2026-12-27 22:35 | `320a6dd` | 4 min 29 s |
| Duplicates | 2026-12-27 22:36 | `320a6dd` | 1 min 33 s |
| Broken | 2026-12-27 22:37 | `320a6dd` | 23 s |

<!-- end: about -->

### The documents

<!-- begin: data -->

| Group | Files | Pages | Invoices | Fields | Line items |
|---|---:|---:|---:|---:|---:|
| Public set of invoice scans (test part) | 26 | 26 | 26 | 181 | 106 |
| Public set of made-up invoices: the ten layouts of its test part | 10 | 10 | 10 | 68 | 0 |
| Public set of photographed till receipts (test part) | 20 | 20 | 20 | 44 | 59 |
| 6 layouts kept aside until the measurement, digital PDF | 18 | 20 | 18 | 144 | 117 |
| The same 6 layouts, scanned | 12 | 13 | 12 | 96 | 82 |
| The same 6 layouts, badly photographed | 6 | 6 | 6 | 48 | 24 |
| Workbooks laid out like an invoice | 4 | – | 4 | 32 | 13 |
| Ledgers with one invoice in each row: XLSX, XLS, CSV | 3 | – | 520 | 4,160 | 0 |
| A CSV file of 5,000 rows | 1 | – | 5,000 | 40,000 | 0 |

<!-- end: data -->

- **Public sets**, with the labels their authors made. The prompts were only tried out on the `train` and `validation` parts. The files counted here are the `test` parts.
  - Scanned invoices from [invoices-donut-data-v1](https://huggingface.co/datasets/katanaml-org/invoices-donut-data-v1) (MIT). Four of them were used once, to choose the size in which the OCR looks at a page.
  - Photos of real till receipts from Indonesia, from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) (CC BY 4.0).
  - Pictures of made-up invoices from [FATURA](https://zenodo.org/records/10371464) (CC BY 4.0, [paper](https://arxiv.org/abs/2311.11856)), one in each of the ten layouts that its authors keep for testing. They are small, at 72 dpi, and their sums are random. So neither line items nor currencies are compared, and nothing is said about what the checks notice.
- **Made-up invoices** in [thirty layouts](../backend/evaluation/layouts), the way suppliers in a dozen countries and seven languages print them. The prompts were tried out on twenty-four of them. Six were kept aside until the measurement, because whoever changes a prompt until it works on some layouts finds it better than it is. Only these six are counted here.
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

| Group | Fields right | Wrong | Missed | Invented | Line items | All right |
|---|---:|---:|---:|---:|---:|---:|
| Public set of invoice scans (test part) | 98.3 % | 3 | 0 | 0 | 100 % | 88.5 % (71–96 %) |
| Public set of made-up invoices: the ten layouts of its test part | 98.5 % | 1 | 0 | 0 | – | 90 % (59–99 %) |
| Public set of photographed till receipts (test part) | 93.2 % | 3 | 0 | 0 | 93.2 % | 90 % (69–98 %) |
| 6 layouts kept aside until the measurement, digital PDF | 95.1 % | 6 | 0 | 1 | 100 % | 83.3 % (60–95 %) |
| The same 6 layouts, scanned | 100 % | 0 | 0 | 0 | 96.3 % | 83.3 % (55–96 %) |
| The same 6 layouts, badly photographed | 95.8 % | 1 | 0 | 1 | 95.8 % | 66.7 % (29–91 %) |
| Workbooks laid out like an invoice | 100 % | 0 | 0 | 0 | 100 % | 100 % (51–100 %) |
| Ledgers with one invoice in each row: XLSX, XLS, CSV | 100 % | 0 | 0 | 0 | – | 100 % (99–100 %) |
| A CSV file of 5,000 rows | 100 % | 0 | 0 | 0 | – | 100 % (99–100 %) |

No invoices were not found at all, which counts as a miss in every field. No invoices were reported that do not exist.

<!-- end: accuracy -->

### By layout

Invoices of which everything was right. First the layouts that were kept aside:

<!-- begin: unseen-layouts -->

| Layout | Digital | Scanned | Badly photographed |
|---|---:|---:|---:|
| Irish wholesaler's form, with a VAT analysis | 3 of 3 | 2 of 2 | 0 of 1 |
| Malaysian, with the total in words | 3 of 3 | 2 of 2 | 1 of 1 |
| Canadian online service, with a link to pay | 3 of 3 | 2 of 2 | 1 of 1 |
| Swiss, in German, with a QR payment slip | 3 of 3 | 1 of 2 | 1 of 1 |
| Italian, typed into a printed form | 0 of 3 | 1 of 2 | 0 of 1 |
| Dutch web shop, with coloured bands | 3 of 3 | 2 of 2 | 1 of 1 |

<!-- end: unseen-layouts -->

And the ones that the prompts were tried out on:

<!-- begin: known-layouts -->

*Not part of this measurement.*

<!-- end: known-layouts -->

### By field

<!-- begin: fields -->

| Field | Public invoices | Public layouts | Public receipts | Unseen digital | Unseen scanned | Unseen photos |
|---|---:|---:|---:|---:|---:|---:|
| Invoice number | 100 % | 100 % | – | 100 % | 100 % | 83.3 % |
| Date | 100 % | 100 % | – | 100 % | 100 % | 100 % |
| Supplier | 96.2 % | 100 % | – | 83.3 % | 100 % | 100 % |
| Customer | 92.3 % | 90 % | – | 83.3 % | 100 % | 100 % |
| Currency | – | – | – | 100 % | 100 % | 100 % |
| Subtotal | 100 % | 100 % | 92.9 % | 94.4 % | 100 % | 100 % |
| Tax | 100 % | 100 % | 90 % | 100 % | 100 % | 100 % |
| Total | 100 % | 100 % | 95 % | 100 % | 100 % | 83.3 % |

<!-- end: fields -->

### Recognising the letters

How many words the OCR got right letter for letter. The AI model is shown the picture of a scan as well, so it can still notice a misread digit.

<!-- begin: reading -->

| Group | Words | Letter for letter | Words with digits | Letter for letter |
|---|---:|---:|---:|---:|
| The same 6 layouts, scanned | 2,515 | 96.5 % | 857 | 94.6 % |
| The same 6 layouts, badly photographed | 1,127 | 69.5 % | 356 | 75.3 % |

<!-- end: reading -->

## Is a person told when something is wrong?

Nobody can expect every invoice to be read without a mistake. What matters more is that a mistake doesn't pass in silence. An invoice counts as "wrong" here if anything was misread, or if the printed invoice itself lacks something or doesn't add up. The column to look at is **wrong, passed**: these are the invoices that would be paid as they are.

<!-- begin: looks -->

| Group | In order, passed | In order, asked | Wrong, asked | Wrong, passed | Caught |
|---|---:|---:|---:|---:|---:|
| Public set of invoice scans (test part) | 17 | 6 | 2 | 1 | 66.7 % |
| 6 layouts kept aside until the measurement, digital PDF | 7 | 1 | 10 | 0 | 100 % |
| The same 6 layouts, scanned | 5 | 0 | 6 | 1 | 85.7 % |
| The same 6 layouts, badly photographed | 0 | 2 | 4 | 0 | 100 % |
| Workbooks laid out like an invoice | 2 | 0 | 2 | 0 | 100 % |
| Ledgers with one invoice in each row: XLSX, XLS, CSV | 468 | 0 | 52 | 0 | 100 % |
| A CSV file of 5,000 rows | 4,500 | 0 | 500 | 0 | 100 % |

<!-- end: looks -->

The photos of receipts are missing from this table, because their labels don't say what is wrong with the receipt itself.

"Asked" means that a person was asked to look at the invoice, not that the mistake itself was noticed. That makes the last column look better than it is:

- **Supplier and customer were swapped in all three digital invoices of the Italian layout.** A person was asked for other reasons: two of them have a flaw that was printed on purpose, and in the third the model filled in a subtotal that isn't there. Nothing pointed at the swap, so by itself it would have passed.

  The cause was found and fixed after the measurement. The supplier's name is printed large, and a smaller heading of the customer's box, a little higher up, came before it in the text that the model is given, so it read as the heading of that name. Large text now comes where it begins. Besides that, both names are now questioned if the e-mail and web addresses on a page carry only the customer's. With the model of the measurement, five other documents of this layout had all five pairs swapped before the change and none after it. **The figures on this page are from before the change.** This layout has now been used to make a fix, so it no longer tells how unseen documents are read.
- **The Swiss scan that passed** has 45 lines. The quantity of two of them was not read, and nobody was told.
- **The published scan that passed** was read right. Its label has the address in the name of the customer. The same goes for another of the three mistakes in this set, and the third label has a number where the name of the supplier should be.
- **On one receipt, "31.000" was read as 31.00**, so all of its amounts are a thousand times too small. The amounts were not questioned. A person was asked because the receipt shows neither a date nor a supplier.

### What the checks notice

How often a flaw of the printed invoice was named exactly, and how often the invoice was sent to a person at all.

<!-- begin: problems -->

| What is wrong with the printed invoice | Invoices | Named | Sent to a person |
|---|---:|---:|---:|
| Invoice number is missing | 141 | 100 % | 100 % |
| Date is missing | 141 | 100 % | 100 % |
| Customer is missing | 2 | 100 % | 100 % |
| Total is missing | 140 | 99.3 % | 100 % |
| Quantity × price is not the amount of the line | 3 | 100 % | 100 % |
| The lines don't add up to the subtotal | 2 | 100 % | 100 % |
| The tax doesn't fit its rate | 2 | 100 % | 100 % |
| Subtotal and tax don't add up to the total | 141 | 100 % | 100 % |

<!-- end: problems -->

## Success and failure

<!-- begin: success -->

| Files | Sent | Ended as they should | Share |
|---|---:|---:|---:|
| Healthy files | 100 | 100 | 100 % |
| Pages of these files | 95 | 95 | 100 % |
| Damaged, hostile or unrelated files | 15 | 15 | 100 % |

<!-- end: success -->

These are the files that should not stop the system, or be mistaken for an invoice:

<!-- begin: broken -->

| File | What happens | What people are told |
|---|---|---|
| An empty file | Refused at once | The file is empty. |
| A Word document | Refused at once | .docx can't be processed. Upload a PDF, JPG, PNG, TIFF, XLSX, XLS or CSV file. |
| A program named .pdf | Refused at once | The file is named .pdf, but it contains something else. |
| A picture named .xlsx | Refused at once | The file is named .xlsx, but it contains a JPEG image. |
| A PDF of which a third arrived | Failed | The PDF is damaged and can't be opened. |
| A PDF with a password | Failed | The PDF is password-protected. Upload a copy without a password. |
| A photo that was cut off | Failed | The image is damaged and can't be opened. |
| A few bytes with the signature of a PNG | Failed | The image is damaged and can't be opened. |
| A picture of 900 million pixels in 110 KB | Failed | The image has too many pixels. |
| A workbook that was cut off | Failed | The workbook is damaged and can't be opened. |
| A workbook that unpacks to a gigabyte | Failed | The workbook is too large once unpacked. |
| A PDF with one damaged page of four | Sent to a person | Page 3 could not be read and is missing from the results. |
| A PDF with an empty page | Sent to a person | No invoice was found in this document. |
| A letter that is not an invoice | Sent to a person | No invoice was found in this document. Its text can still be searched. |
| A table without invoices | Sent to a person | No invoice was found in this document. Its text can still be searched. |

<!-- end: broken -->

## How long it takes

One file at a time, from the start of the upload until the answer says it is ready. "Searchable" comes a moment later, because the search index is filled last.

<!-- begin: times -->

| File | Measured | Ready: half within | Longest | Searchable: half within |
|---|---:|---:|---:|---:|
| A digital PDF of one page | 3 | 3.1 s | 3.4 s | 3.2 s |
| A scanned page | 3 | 10.0 s | 10 s | 10 s |
| A bad photo | 3 | 13 s | 13 s | 13 s |
| An Excel workbook | 3 | 5.7 s | 6.2 s | 5.8 s |
| A CSV file of 5,000 rows | 1 | 19 s | – | 1 min 7 s |

<!-- end: times -->

Many files at once. One computer runs everything at the same time: API, database, queue, one process for reading pages, one for asking the AI model and one for the search index. The free access sets the pace here: only one question was asked at a time, to stay below 15 a minute, where a worker would otherwise ask eight at once.

<!-- begin: throughput -->

| Group | Files | Pages | All ready after | Pages a minute | Invoices a minute |
|---|---:|---:|---:|---:|---:|
| Public set of invoice scans (test part) | 26 | 26 | 2 min 38 s | 10 | 10 |
| Public set of made-up invoices: the ten layouts of its test part | 10 | 10 | 47 s | 13 | 13 |
| Public set of photographed till receipts (test part) | 20 | 20 | 1 min 28 s | 14 | 14 |
| 6 layouts kept aside until the measurement, digital PDF | 18 | 20 | 2 min 14 s | 9 | 8 |
| The same 6 layouts, scanned | 12 | 13 | 1 min 25 s | 9 | 8 |
| The same 6 layouts, badly photographed | 6 | 6 | 1 min | 6 | 6 |
| Workbooks laid out like an invoice | 4 | – | 18 s | – | 13 |
| Ledgers with one invoice in each row: XLSX, XLS, CSV | 3 | – | 1 min | – | 520 |
| A CSV file of 5,000 rows | 1 | – | 19 s | – | 15,625 |

<!-- end: throughput -->

Answers of the API, with all of the files above in the database:

<!-- begin: requests -->

| Request | Asked | Half within | 95 % within | Longest |
|---|---:|---:|---:|---:|
| The list of documents | 50 | 21 ms | 30 ms | 36 ms |
| One document | 50 | 17 ms | 22 ms | 27 ms |
| One invoice with everything that was read | 50 | 13 ms | 17 ms | 20 ms |
| Numbers for the overview | 50 | 17 ms | 20 ms | 22 ms |
| A search by number | 50 | 27 ms | 33 ms | 36 ms |
| A search by meaning | 50 | 47 ms | 56 ms | 65 ms |
| A list with filters | 50 | 15 ms | 20 ms | 24 ms |
| All of these from 8 clients at once | 700 | 0.11 s | 0.23 s | 0.40 s |

<!-- end: requests -->

## Comparing files

Each pair of files is about the same invoices, but one side was changed on purpose: totals, taxes, dates, numbers, suppliers and lines are altered, invoices left out and others added. What the comparison reports is then held against the list of what was done. A **false alarm** is a difference that nobody planted, such as a mistake in reading.

<!-- begin: comparisons -->

| Comparison | Invoices | Pairs right | Differences planted | Found | False alarms | It took |
|---|---:|---:|---:|---:|---:|---:|
| A digital PDF against an Excel ledger | 12 and 13 | 12 of 12 | 8 | 8 (100 %) | 0 | 51 ms |
| A scanned PDF against a CSV ledger | 6 and 7 | 6 of 6 | 3 | 3 (100 %) | 0 | 47 ms |
| A digital PDF against another one, line by line | 6 and 7 | 6 of 6 | 3 | 3 (100 %) | 0 | 35 ms |
| A CSV file of 5,000 rows against a ledger of the same invoices | 5,000 and 4,780 | 4,768 of 4,768 | 2,093 | 2,093 (100 %) | 0 | 2.2 s |

<!-- end: comparisons -->

### Duplicates

<!-- begin: duplicates -->

| What was sent | Count | Called a duplicate |
|---|---:|---:|
| The same file again, under another name | 3 | 3 |
| A scan of an invoice that had come as a digital PDF | 3 | 3 |
| Invoices that came only once | 616 | 0 |

<!-- end: duplicates -->

## Searching

The questions are put to all invoices of the accuracy tests at once. For the last two rows, "right" means that the thing asked for is among the lines of the invoice.

<!-- begin: search -->

| Question | Asked | First hit is right | Right one among ten | Hits that are right |
|---|---:|---:|---:|---:|
| An invoice number | 40 | 40 | 40 | 100 % |
| The name of a supplier | 25 | 25 | 25 | 35.7 % |
| An amount | 25 | 25 | 25 | 100 % |
| Goods, in the words of the invoice | 10 | 10 | 10 | 98.9 % |
| Goods, in other words or another language | 25 | 15 | 19 | 72.8 % |

Another 15 questions were about things that are on no invoice. The right answer is none, but 12 of them got hits, 58 in all.

<!-- end: search -->

## What these numbers don't say

- **How sure they are.** Most groups have between 6 and 26 invoices. One more mistake in a group of ten moves its share by ten points.
- **How well it reads your invoices.** Real letterheads, stamps, handwriting and creases are not part of this. The public sets are the closest thing to it, and they cover one style of invoice and receipts from one country. Before relying on it, measure it with a few hundred of your own.
- **How well another AI model reads.** The numbers belong to the model that is named above. A change of `DOCINTEL_AI_MODEL` asks for a new measurement.
- **How the search does with your questions.** The questions were written by the author of the system, who also chose the point at which a hit counts as related, although on other questions.
- **How fast it is on a server.** One computer does everything, from the database to the OCR, and the AI provider answers as fast as it does that day.

## Measure it yourself

The AI model reads about 1,700 invoices for the whole measurement, which its provider charges for, or about 150 with `--small`. All of the documents are public or made up. [The README](../README.md#give-it-an-ai-model) says how to set up a model.

Start an installation with an empty database and without a limit on requests, in one terminal:

```sh
cd backend
DOCINTEL_REQUESTS_PER_MINUTE=100000 uv run python ../scripts/dev.py --name evaluation --fresh --no-web
```

Then, in another one:

```sh
cd backend
uv run python -m evaluation.run --small --machine "What it runs on"
uv run python -m evaluation.report
```

`--only public,broken` measures some parts, and `--seed 50000` uses other invoices.
