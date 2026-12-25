import { CircleAlert, Highlighter, PenLine } from "lucide-react";
import { Slip, SlipBox } from "@/components/slip";

/** Explains the inks on a small example, before anyone has to rely on them. */
export function InkKey() {
  return (
    <figure className="w-full max-w-md">
      <figcaption className="mb-3 max-w-sm text-ink-strong">
        Every value shows where it comes from. This is how to read a filled-in form:
      </figcaption>
      <Slip className="grid-cols-2">
        <SlipBox label="Supplier" className="col-span-2">
          <p className="py-0.5 font-medium text-md text-print">Hollis &amp; Reed Ltd</p>
          <p className="text-ink-strong text-sm">Black was read from the document.</p>
        </SlipBox>
        <SlipBox label="Invoice number">
          <p className="flex items-center gap-1.5 py-0.5 font-medium text-md text-pen">
            <PenLine aria-hidden size={15} /> HR-4471
          </p>
          <p className="text-ink-strong text-sm">Blue was written by a person.</p>
        </SlipBox>
        <SlipBox label="Invoice date" tone="look">
          <p className="flex items-center gap-1.5 py-0.5 font-medium text-md text-print">
            <Highlighter aria-hidden size={15} />
            <span className="swipe mx-1">3 Apr 2026</span>
          </p>
          <p className="text-ink-strong text-sm">Highlighted still needs a look.</p>
        </SlipBox>
        <SlipBox label="Total" tone="wrong" className="col-span-2">
          <p className="flex items-center gap-1.5 py-0.5 font-medium text-md text-wrong figures">
            <CircleAlert aria-hidden size={16} /> 1,250.00 EUR
          </p>
          <p className="text-ink-strong text-sm">
            Red doesn’t add up: subtotal and tax come to 1,200.00.
          </p>
        </SlipBox>
      </Slip>
    </figure>
  );
}
