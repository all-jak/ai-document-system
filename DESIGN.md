---
name: AI Doc System
description: A payment slip printed in drop-out ink, where the colour of a value says who it comes from.
colors:
  paper: "oklch(1 0 0)"
  ground: "oklch(0.945 0.03 178)"
  wash: "oklch(0.975 0.014 178)"
  rail: "oklch(0.86 0.065 178)"
  rail-strong: "oklch(0.815 0.075 178)"
  rule: "oklch(0.83 0.05 178)"
  rule-strong: "oklch(0.62 0.085 180)"
  ink: "oklch(0.42 0.07 183)"
  ink-strong: "oklch(0.3 0.05 185)"
  press: "oklch(0.45 0.075 183)"
  press-strong: "oklch(0.38 0.063 184)"
  print: "oklch(0.2 0.012 200)"
  pen: "oklch(0.46 0.21 264)"
  pen-wash: "oklch(0.945 0.022 264)"
  selection: "oklch(0.86 0.068 264)"
  marker: "oklch(0.93 0.165 102)"
  marker-wash: "oklch(0.975 0.06 102)"
  marker-rule: "oklch(0.62 0.125 88)"
  wrong: "oklch(0.49 0.195 27)"
  wrong-wash: "oklch(0.955 0.022 22)"
typography:
  2xl:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "1.5625rem"
    fontWeight: 600
    lineHeight: "2rem"
  xl:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "1.3125rem"
    fontWeight: 600
    lineHeight: "1.75rem"
  lg:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: "1.5rem"
  md:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "1rem"
    fontWeight: 500
    lineHeight: "1.375rem"
  base:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: "1.25rem"
  sm:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: "1.125rem"
  xs:
    fontFamily: "Atkinson Hyperlegible Next, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: "1rem"
  mono:
    fontFamily: "Atkinson Hyperlegible Mono, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: "1.125rem"
rounded:
  box: "2px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
components:
  button-solid:
    backgroundColor: "{colors.press}"
    textColor: "{colors.paper}"
    rounded: "{rounded.box}"
    height: "36px"
    padding: "0 14px"
  button-solid-hover:
    backgroundColor: "{colors.press-strong}"
  button-solid-active:
    backgroundColor: "{colors.ink-strong}"
  button-solid-disabled:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.ink}"
  button-plain:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.box}"
    height: "36px"
    padding: "0 14px"
  button-plain-hover:
    backgroundColor: "{colors.wash}"
  button-plain-active:
    backgroundColor: "{colors.ground}"
  button-quiet:
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.box}"
    height: "36px"
    padding: "0 14px"
  button-quiet-active:
    backgroundColor: "{colors.rail}"
  button-danger:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.wrong}"
    rounded: "{rounded.box}"
    height: "36px"
    padding: "0 14px"
  button-danger-hover:
    backgroundColor: "{colors.wrong-wash}"
  button-danger-active:
    backgroundColor: "{colors.wrong}"
    textColor: "{colors.paper}"
  button-small:
    typography: "{typography.sm}"
    height: "28px"
    padding: "0 10px"
  slip-box:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.print}"
    typography: "{typography.md}"
    padding: "6px 12px 8px"
  slip-box-look:
    backgroundColor: "{colors.marker-wash}"
  slip-box-wrong:
    backgroundColor: "{colors.wrong-wash}"
    textColor: "{colors.wrong}"
  slip-box-person:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.pen}"
  sheet:
    backgroundColor: "{colors.paper}"
  sheet-row-hover:
    backgroundColor: "{colors.wash}"
  filter-tab:
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.box}"
    height: "32px"
    padding: "0 12px"
  filter-tab-hover:
    backgroundColor: "{colors.rail}"
  filter-tab-chosen:
    backgroundColor: "{colors.ink-strong}"
    textColor: "{colors.paper}"
  nav-item:
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.box}"
    height: "36px"
    padding: "0 10px"
  nav-item-hover:
    backgroundColor: "{colors.rail-strong}"
  nav-item-here:
    backgroundColor: "{colors.paper}"
  problem-note:
    backgroundColor: "{colors.wrong-wash}"
    textColor: "{colors.print}"
    padding: "12px 16px"
  hint:
    backgroundColor: "{colors.ink-strong}"
    textColor: "{colors.paper}"
    typography: "{typography.sm}"
    rounded: "{rounded.box}"
    padding: "4px 8px"
  toast:
    backgroundColor: "{colors.ink-strong}"
    textColor: "{colors.paper}"
    rounded: "{rounded.box}"
    padding: "8px 8px 8px 14px"
---

# Design System: AI Doc System

## Overview

**Creative North Star: "The Payment Slip"**

AI Doc System looks like a form printed in an ink that a scanner cannot see. The form itself is sea green: the ground, the side rail, the rules, the labels, the buttons. White boxes are knocked out of that tint wherever data sits. Everything inside a box is in another ink, and the ink says where the value comes from: black was read from the document, ballpoint blue was written or decided by a person, yellow highlighter needs a look, red does not add up or failed.

This is a tool that people work in for hours, so it is dense, flat and quiet. Whatever passed every check has no colour of its own. The strongest things on a screen are the yellow and red marks and one solid green button. The same marks appear in the form and on the picture of the page, so a value and its source can be matched at a glance.

The tokens are in `frontend/src/app/globals.css`. Tailwind's own colours, fonts, text sizes, radii, shadows, easings and animations are switched off there, so a class such as `text-gray-500`, `rounded-lg` or `shadow-md` does nothing. Spacing, widths and breakpoints are Tailwind's defaults. There is a light theme only.

**Key Characteristics:**
- Five inks, each with one job. Colour is never decoration.
- White boxes in a sea green tint, divided by thin green rules.
- Small green labels above larger black values.
- Square corners, no floating cards, one shadow for what lies above the page.
- One typeface. The fixed-width cut is only for text quoted as printed.

## Colors

One green family draws the interface. Black, blue, yellow and red belong to the data.

### Primary: the form (green)
- **Ground** (`ground`): the page background, and the bar with the decision at the foot of a review.
- **Wash** (`wash`): a row or a plain button under the pointer, the line being edited, disabled buttons, keyboard keys, and the placeholder of a large area.
- **Rail** (`rail`): the side rail, the edge of a spreadsheet, a chosen row or file, words that matched a search, small loading placeholders, and pages that were read in the page map.
- **Rail Strong** (`rail-strong`): the pointer on something that already lies on `rail`.
- **Rule** (`rule`): lines between rows inside a white box.
- **Rule Strong** (`rule-strong`): the outer edge of boxes, inputs and plain buttons, and the line under a table head.
- **Ink** (`ink`): labels, table heads, placeholders, currency codes, file icons, and the word "None" for a value that is not there.
- **Ink Strong** (`ink-strong`): interface text and headings (the default text colour), the focus outline, the chosen filter, hints and messages.
- **Press** (`press`, `press-strong` under the pointer): the solid button and progress bars.

### Neutral: the paper and what is printed on it
- **Paper** (`paper`): the white of every box that holds data. Plain buttons and the current page in the rail are white too.
- **Print** (`print`): values, file names and messages about them. Set `text-print` on anything that comes from a document. Without it, text is green and reads as part of the form.

### Secondary: the pen (blue)
- **Pen** (`pen`): a corrected or confirmed value, "Approved" and "Set aside", the name of whoever did something, the entry "Unsaved" in the rail, the text cursor, the frame around words being picked from the page, and the frame while files are dragged over the window.
- **Pen Wash** (`pen-wash`): the active mark of a value that a person wrote, and a spreadsheet cell about to be picked.
- **Selection** (`selection`): behind text that somebody selects.

### Tertiary: the highlighter and the red
- **Marker** (`marker`): the highlighter stroke. It lies behind words as the `swipe` utility, or over a spot on the page.
- **Marker Wash** (`marker-wash`): the background of a box or a notice that needs a look.
- **Marker Rule** (`marker-rule`): the edge of such a notice, and of a yellow mark in the page map.
- **Wrong** (`wrong`): a value that does not add up, a difference between two files, a file or page that failed, an input that cannot be read, and the button in `Confirm` for what cannot be taken back.
- **Wrong Wash** (`wrong-wash`): the background of a red box, and of the characters that differ.

### Named Rules

**The Five Inks Rule.** Choose the colour by asking who says this. The app says it: green. The document says it: `print`. A person says it: `pen`. Nobody is sure: `marker`. It is wrong or it failed: `wrong`.

**The Quiet Pass Rule.** Success is not a colour. "Done", "Passed all checks" and "Equal" are a tick in the green of the interface. Only `pen` marks an approval, because a person gave it.

**The Green Match Rule.** Words that matched a search are marked with `rail` (`Snippet` in `frontend/src/features/search/results.tsx`). Yellow would say that they need a look.

**The Second Sign Rule.** An ink never stands alone. It comes with an icon, a word, or both, and the icons are fixed:

| Meaning | Icon | Ink |
| --- | --- | --- |
| Needs a look | `Highlighter` | `print` on yellow |
| Does not add up, or a problem | `CircleAlert` | `wrong` |
| A file or step failed | `CircleX` | `wrong` |
| Changed by a person | `PenLine` | `pen` |
| Approved, set aside | `CheckCheck`, `CircleSlash` | `pen` |
| Passed, equal, done | `Check` | `ink-strong` |
| Only information | `Info` | `ink` |

**The Tested Pair Rule.** `frontend/src/app/tokens.test.ts` lists which text colour is readable on which background: at least 7:1 for `print` and `ink-strong`, 4.5:1 for the others, 3:1 for the edges of controls. Before you put text on a background that is not listed there, add the pair to the test. The same test keeps the browser's own bar (`themeColor`) and the icon of the tab in these colours.

## Typography

**Body Font:** Atkinson Hyperlegible Next, falling back to `sans-serif`
**Label/Mono Font:** Atkinson Hyperlegible Mono, falling back to `monospace`

Atkinson Hyperlegible is drawn so that 0 and O, or 1, l and I, cannot be confused, which is what matters when people compare invoice numbers. Both cuts are served from `frontend/src/fonts/`. Letters such as ł and ő are in a second file that is fetched only when a page shows one.

### Hierarchy
- **Page title** (`font-semibold text-2xl`, 25px/32px): the one `h1` of a page.
- **Title in a work view** (`font-semibold text-xl`, 21px/28px): the invoice in a review and in a pair, where space is short. Also the name on the sign-in page.
- **Section title** (`font-semibold text-lg`, 18px/24px): dialogs, empty lists, and sections of a page. The search box uses the same size at normal weight.
- **Value** (`text-md`, 16px/22px): what is written in a box. It is `font-medium` when there is a value and normal weight for "None". Also the tabs of a document.
- **Body** (`text-base`, 14px/20px): the default for everything else. Names that lead somewhere are `font-medium`.
- **Small** (`text-sm`, 13px/18px): notes under a value, small buttons, hints, spreadsheet cells, counts.
- **Label** (`text-xs`, 12px/16px, `text-ink`): the label of a box, table heads, currency codes.

Weights are 400, 500 and 600. Labels are written in normal sentence case, without extra letter spacing. Running text is kept to `max-w-prose`.

### Named Rules

**The As Printed Rule.** `font-mono` is only for text quoted exactly as it stands in the document, such as the quote under a value in `FieldBox`. Amounts, dates and invoice numbers in the interface use the normal cut.

**The Column Rule.** Numbers that are compared stand below each other: right-aligned, with the `figures` utility (tables have it already). Show an amount with `Money`, which gives the currency a fixed width so that the digits line up.

## Layout

**Shell.** From 768px (`md`) there is a side rail, 208px wide. It narrows to 56px with icons only on pages where a document stands beside something else (`NEEDS_ROOM` in `frontend/src/features/shell/app.tsx`). Below 768px it becomes a bar at the bottom edge, 56px high, with an icon over each word.

**Pages.** An ordinary page is one column: `mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8`. The title is on the left and the actions on the right, and they wrap when there is no room. Closely related parts, such as filters and their list, are `gap-3` apart.

**Work views.** From 1024px (`lg`) a review and a pair fill the window, and each side scrolls by itself. In a review the page takes 55% and the form 45%, with the decision always visible at the foot. Below that width, the page stays at the top at 42% of the window height while the form scrolls under it.

**What stays in place.** In a small window the page above, the buttons below and the bar at the bottom edge cover part of what scrolls. Whatever gets the keyboard is scrolled clear of them, by the `scroll-padding` in `globals.css`. When something else is made to stay in place, its height belongs in there too.

**Density.** Table rows have `px-3 py-2.5` cells, and the first and last cell keep 16px to the edge. Boxes in a form touch and share one rule. A form in a pane asks for the width of its pane with `@container`, `@md` and `@lg`, not for the width of the window. Below 512px a line item takes two rows, so that its description is not cut off. With all its columns it takes one row more.

**Phones.** A table keeps its content and becomes a grid: what stood in further columns moves below the name (`PLACES` in `frontend/src/features/inbox/inbox.tsx`). Columns that only help on a wide screen are hidden. Two links directly below each other get enough line height for a finger. Text in an input is at least 16px high where fingers are used (`pointer-coarse:text-md`), because an iPhone enlarges the whole page for anything smaller.

## Elevation & Depth

The interface is flat. Depth comes from tone: `ground` lies lowest, `rail` marks the frame, and `paper` is where data is. Boxes on a page have a border and no shadow.

### Shadow Vocabulary
- **Above** (`shadow-above`: `0 6px 20px -4px oklch(0.3 0.05 185 / 0.28), 0 2px 5px oklch(0.3 0.05 185 / 0.14)`): dialogs, messages and the list of a file picker.

Dialogs also dim the page with `ink-strong` at 45%. From bottom to top the layers are: bars that stick (`z-20`), the rail (`z-30`), backdrops, hints and lists (`z-40`), dialogs and messages (`z-50`), signing in again (`z-60`).

### Named Rules

**The Nothing Floats Rule.** `shadow-above` is only for something that lies over the page and goes away again. If it belongs to the page, give it a rule instead.

## Shapes

Controls have 2px corners (`rounded-box`): buttons, filters, chips, keys, hints, messages and dialogs. Boxes that hold data are fully square: `Slip`, `Sheet`, notices. No other radius exists.

Rules are 1px. `rule-strong` goes around a box, `rule` between its rows. A form has a single line between two boxes, because `Slip` is a grid with 1px gaps over a `rule-strong` background. A dashed edge means that something can be dropped or is being drawn: the upload strip, the frame while dragging, a selection on the page.

The highlighter stroke is the only irregular shape. The `swipe` utility draws it slightly uneven at both ends and reaches 5px past the words, so leave room beside it (`Status` adds `ml-1`).

Icons come from `lucide-react`, are drawn in outline at 12 to 20px, and carry `aria-hidden` because a word or a label is always there. In a normal button they are 17px with a stroke of 1.9.

## Components

### Buttons
Flat and square, with one clear main action. Use `Button`, or `buttonClass()` for a link that looks like one (`frontend/src/components/button.tsx`).
- **Solid** (`press`, white text): the next step of the work, such as "Review 18 invoices" or "Approve". One per view.
- **Plain** (white, `rule-strong` edge): everything else that has a visible place. This is the default.
- **Quiet** (no edge, `rail` at 60% under the pointer): icon buttons, "Skip", "Discard".
- **Danger** (white, red edge and text, filled red while pressed): only the button that confirms in `Confirm`. The button that opens the dialog is plain.
- **Sizes:** 36px high, or 28px with `size="small"` inside lists and boxes. A button without text needs a `label`, and a `Hint` unless it is the cross that closes something.
- **States:** colours change in 150ms. `busy` swaps the icon for a turning circle and blocks another press. Disabled buttons turn pale green and keep readable text. Focus shows the common outline.

When an invoice has something that does not add up, "Approve as it is" is plain instead of solid. The app does not recommend it.

### Form boxes (`Slip`, `SlipBox`)
The box of a printed form (`frontend/src/components/slip.tsx`). Sign-in and the search filters use it as well as invoices. Only five inputs are something else: the search box, the file name filter, the page number, the cells of the line items, and the tick box among the keyboard shortcuts.
- **Structure:** `Slip` is the grid. `SlipBox` has the label at its upper edge, a few words about the value on the right (`aside`), and the value below. With `row` the label stands beside the value, for a column of amounts. The input gets `slipInput`, and a `select` also gets `slipSelect`.
- **Tones:** `plain` and `person` are white, `look` is `marker-wash`, `wrong` is `wrong-wash`.
- **Focus:** the whole box gets a 2px `ink-strong` outline, and the input shows none of its own.
- **Error:** the box turns red and says below the value what is wrong. The input has `aria-invalid` and points to that text.
- **Empty:** "None" or "Any" in `ink`. A value that should be there and is missing has a yellow box with "Missing" and no placeholder.
- **Uncertain:** a highlighter stroke behind the value (`Stroke`), "Check this" beside the label, and a small tick button to confirm it.
- **More than one reading:** "03/04/2026" and "1.234" can mean two things. The box turns red, says so, and offers each reading as a small button (`Choices` in `frontend/src/features/review/field-box.tsx`). Nothing is chosen for the person.
- **Two people:** the same red box with "Somebody else changed this to 1,250.00." and the buttons "Use theirs" and "Keep mine". Only a value that both have changed asks for this. Everything else is put together without a question.
- **What is heard:** the word beside the label and the text below the value are read out with the box (`heardWith` in `frontend/src/features/review/say.tsx`), because the colour is not.

### Line items
A table of small inputs in one white field (`frontend/src/features/review/lines.tsx`).
- The numbers stand in columns below their heads. Where they take a row of their own, the first one begins where the description begins.
- The discount and the tax amount of a line have columns only if the invoice has them, or after "Show discount and tax".
- The cross removes a line at once. "Bring back the removed line" stands below the table for as long as nothing is saved, so no question is asked first.
- Up to 60 lines are shown, or as many as it takes to include the last one that needs a look. A button shows the rest.

### Marks on the page
The place a value was read from, on the picture of the page and in a spreadsheet (`frontend/src/features/pages/printed-page.tsx`, `frontend/src/features/pages/sheet-grid.tsx`).
- `Look` in `frontend/src/features/pages/mark.ts` names the states: `read`, `person`, `look`, `wrong`, `empty`. The form and the page use the same ones.
- On a printed page, `read` is a 1px `rule-strong` frame, `person` and `wrong` are 2px frames in their ink, and `look` is a yellow area. All of them multiply with the picture, so the print stays readable.
- The active one has the same `ink-strong` frame and the same tint as its box in the form, instead of the frame in its own ink. Focusing a box lights its place, and clicking a mark leads to its box.

### Status
The state of a file or an invoice: an icon and a word (`frontend/src/components/status.tsx`). Take the entry from `DOCUMENT_STATUS` or `INVOICE_STATUS` and never write the words by hand. "Needs review" is a highlighter stroke, "Failed" is red, a person's decision is blue, and the rest is plain green. There are no pills or badges.

### Lists (`Sheet`)
One white field with a `rule-strong` edge (`frontend/src/components/list.tsx`).
- `th` and `td` are the classes for cells. Rows are divided by `rule`, turn to `wash` under the pointer, and the last row has no line. A chosen row is `rail`.
- A row leads somewhere through one real link in it. The rest of the row only makes the target larger for the mouse (`useRowLink`).
- While new results load, the old ones stay at 60% opacity. The first time, `Blank` holds the places in the shape of the coming content, and `Loading` says it to screen readers.
- An empty list uses `Empty`: a title that says what is so, a sentence on why or what to do, and a button if there is something to do.

### Filters and tabs
- **`FilterTabs`** narrow the list below. The chosen one is filled with `ink-strong`, and each can show its count.
- **`Tabs`** switch between views of the same thing. The active one has a 3px `ink-strong` line that slides there in 200ms.

### Navigation
The rail in `rail` green, with the current page as a white field in semibold. The number of invoices waiting for review is a highlighter stroke, on every page. With icons only, each has a `Hint` on its right.

Changes that were not saved stay while somebody looks at something else. Then the rail has one more entry, "Unsaved" in `pen` with `PenLine`, which leads back to them.

### Notices
- **`Notice`:** a few words above what they are about (`frontend/src/components/notice.tsx`). `look="wrong"` has a red edge, `wrong-wash` and `CircleAlert`. `look="look"` is for what needs attention but did not fail: `marker-rule` edge, `marker-wash` and `Highlighter`. An action stands on its right, or below it where there is no room.
- **`ProblemNote`:** a red `Notice` for a request that failed, with "Try again" where that helps. It stands where the failed thing would have been.
- **List of problems:** a white box with one row per problem, the icon in its ink and the text in `print`. In a review each row leads to its box. On the page of a file it ends with what can be done about it: "Try again" and "Accept", or for copies "Cross-check both" and "Set aside all 11", which becomes "Reopen all 11" in the same place.
- **A page that cannot be shown** has a red `Notice` where the picture would be, and no empty sheet, which could be taken for a blank page.
- **Messages:** `tell()` says that something was done and can offer to take it back. `warn()` says that it did not work. Both are dark green and stay 4 seconds, 8 with an action, and 10 for a problem.
- **`Confirm`:** asks before something that cannot be taken back. The button repeats the action ("Delete this file"), never just "OK". "Cancel" has the keyboard first.
- **Signing in again:** when a session ends, a layer in `ground` covers the whole window until the same person is back. The work below it stays as it was.

### Pages as marks
One mark is one page, so a few failed pages among a thousand can be seen and counted. `PageMarks` shows the progress of a file with up to 24 marks, and as a strip beyond that. The map in `frontend/src/features/documents/pages-tab.tsx` shows every page: `rail` was read, `marker` is worth a look, `wrong` could not be read, white is still waiting. Below it are a legend with counts and buttons for the pages that need one.

### Sums
Where there is something to add up, the subtotal and the total stand beside the sum they have to agree with: "5 lines come to 5,056.00", or "5 lines and shipping" where the subtotal has the shipping in it, with a tick, or in red with how far it is off (`frontend/src/features/review/totals.tsx`).

### Presses and the keyboard
People press fast and often, and buttons change under their fingers.
- **The Half Second Rule.** Whatever takes the place of something that was just pressed takes no press for 500ms (`useGuard` in `frontend/src/lib/use-guard.ts`), so that the second half of a double click cannot approve an invoice nobody has seen. It holds for the decision on an invoice, the problems of a file, removing lines, and the red button of a question.
- **The Kept Place Rule.** After a press the keyboard stays on the same button if that can be pressed again, for example because saving failed. If the button is gone, it goes on where the work goes on (`useKeptFocus` in `frontend/src/lib/use-kept-focus.ts`). It is never sent back to the top of the page, and never taken from where somebody went in the meantime.
- **Shortcuts** with a single key can be turned off in the list of shortcuts. A held key counts once.

### Motion
Motion only shows that something changed. Colours and opacity take 150ms. Messages, the tab line and progress bars take 200ms, with `ease-out` (`cubic-bezier(0.22, 1, 0.36, 1)`) for the first two. Two animations repeat, `waiting` on placeholders and `turning` on a busy button. With reduced motion, everything is cut to 1ms.

## Do's and Don'ts

### Do:
- **Do** set `text-print` on everything read from a document, and `text-pen` on everything a person wrote or decided, including their name.
- **Do** use `SlipBox` for every labelled field and `Sheet` for every list, before you build something new.
- **Do** give each ink its icon or word from the table above. Someone who cannot see the colour must get the same message.
- **Do** keep the 2px `ink-strong` outline on whatever has the focus. Where an edge would cut it off, move it inside with `-outline-offset-2`.
- **Do** align amounts on the right with `figures` or `Money`.
- **Do** put new colour pairs into `frontend/src/app/tokens.test.ts`.
- **Do** say in a notice what happened and what can be done next.
- **Do** tell somebody about everything that failed, also what went on in the background. A button that turns forever is not an answer.

### Don't:
- **Don't** use `marker` for anything that does not need a look: no search matches, no "new", no emphasis.
- **Don't** use `pen` for links or buttons. Links keep the ink of their text and are underlined, in lists only under the pointer.
- **Don't** show success in a colour of its own. A tick in `ink-strong` is enough.
- **Don't** use `wrong` for a warning. If a person only has to look at it, it is yellow.
- **Don't** put a shadow on page content or wrap it in cards, and don't use a radius above 2px.
- **Don't** use `font-mono` for amounts, dates or codes of the interface.
- **Don't** write colour values into components. Use the tokens in `frontend/src/app/globals.css`.
- **Don't** add dark theme classes. The app declares `colorScheme: "light"`.
