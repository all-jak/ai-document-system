"use client";

import { Check, CircleAlert } from "lucide-react";
import type { FieldName, InvoiceDetail } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { sameValue, subtract } from "@/lib/decimal";
import { amount, count, listing } from "@/lib/format";
import { currencyOf, type Draft, linesOf } from "./draft";
import { FieldBox, type FormProps } from "./field-box";
import { type Box, TOTALS } from "./fields";
import { read } from "./reading";
import { type Check as Comparison, checksOf } from "./sums";

const NAMES = {
  subtotal: "subtotal",
  discount: "discount",
  shipping: "other charges",
  tax: "tax",
};

/** The amounts at the foot of the invoice, each beside the sum it has to agree with. */
export function Totals(form: FormProps) {
  const { invoice, draft } = form;
  const now = amountsNow(invoice, draft);
  const checks = checksOf(now, draft.kind ?? invoice.document_type);
  const currency = currencyOf(invoice, draft);

  return (
    <section aria-label="Totals" className="flex flex-col pt-px">
      {TOTALS.map((name) => (
        <div
          key={name}
          className="-mt-px flex flex-col-reverse @md:grid @md:grid-cols-[minmax(0,1fr)_minmax(0,18.5rem)]"
        >
          <div className="flex flex-col justify-center @md:items-end @md:pr-3">
            {checks
              .filter((check) => check.field === name)
              .map((check) => (
                <Sum
                  key={check.parts.join()}
                  text={saying(check, now.lines.length)}
                  sum={check.sum}
                  compared={check.printed}
                  failed={failed(
                    invoice,
                    draft,
                    check.parts[0] === "lines" ? "line_sum_mismatch" : "total_mismatch",
                  )}
                  currency={currency}
                />
              ))}
          </div>
          <FieldBox name={name} row className="border border-rule-strong" {...form} />
        </div>
      ))}
    </section>
  );
}

/** "Subtotal, other charges and tax come to" */
function saying({ parts, taxIncluded }: Comparison, lines: number): string {
  const called = { ...NAMES, lines: count(lines, "line") };
  const names = listing(parts.map((part) => called[part]));
  const several = parts.length > 1 || (parts[0] === "lines" && lines > 1);
  const subject = names.charAt(0).toUpperCase() + names.slice(1);
  return `${subject}${taxIncluded ? ", tax included," : ""} ${several ? "come" : "comes"} to`;
}

/** Whether the server found this sum wrong. Null while a change is waiting to be checked. */
function failed(invoice: InvoiceDetail, draft: Draft, code: string): boolean | null {
  const touched = draft.lines !== null || TOTALS.some((name) => draft.fields[name] !== undefined);
  return touched ? null : invoice.issues.some((issue) => issue.code === code);
}

/**
 * The sum itself is only arithmetic. Whether it is close enough is for the server to say, which
 * knows about rounding and prices that include tax. Until a change is saved, only an exact match
 * counts as right, and nothing is called wrong.
 */
function Sum({
  text,
  sum,
  compared,
  failed,
  currency,
}: {
  text: string;
  sum: string;
  compared: string | null;
  failed: boolean | null;
  currency: string | null;
}) {
  const off = compared === null || failed === false ? "0" : subtract(compared, sum);
  const right = compared !== null && (failed === null ? sameValue(sum, compared) : !failed);
  const Icon = failed ? CircleAlert : right ? Check : null;
  return (
    <p className={cx("flex gap-1.5 py-1.5 text-sm", failed && "text-wrong")}>
      {Icon && <Icon aria-hidden size={15} strokeWidth={2.2} className="mt-px shrink-0" />}
      <span>
        {text}{" "}
        <span className="whitespace-nowrap font-medium figures">{amount(sum, currency)}</span>
        {off !== "0" && (
          <>
            ,{" "}
            <span className="whitespace-nowrap figures">
              {amount(off.replace("-", ""), currency)}
            </span>{" "}
            {off.startsWith("-") ? "more" : "less"} than this
          </>
        )}
      </span>
    </p>
  );
}

function amountsNow(invoice: InvoiceDetail, draft: Draft) {
  const currency = currencyOf(invoice, draft);
  const now = (name: Box, typed: string | undefined, first: string | null) => {
    if (typed === undefined) return first;
    const meant = read(name, typed, { currency });
    return "value" in meant ? meant.value : null;
  };
  const total = (name: FieldName) => now(name, draft.fields[name], invoice.fields[name].value);
  const lines = linesOf(invoice, draft).map(({ from, typed }) => {
    const first = from === null ? null : (invoice.line_items[from]?.amount ?? null);
    return now("amount", typed.amount, first);
  });
  return {
    lines,
    subtotal: total("subtotal"),
    discount: total("discount"),
    shipping: total("shipping"),
    tax: total("tax"),
    total: total("total"),
  };
}
