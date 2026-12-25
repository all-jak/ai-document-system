"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { CurrencyOptions, Slip, SlipBox, slipInput, slipSelect } from "@/components/slip";
import { INVOICE_STATUS } from "@/components/status";
import { optionsQuery } from "@/lib/api/queries";
import { cx } from "@/lib/cx";
import { TYPES } from "@/lib/kind";
import { useQueryState, useTypedState } from "@/lib/use-query-state";
import type { FilterName, Troubles } from "./filters";

type Box = { name: FilterName; label: string; troubles: Troubles };

/** What an invoice has to be like to be listed. Everything in it is kept in the address. */
export function FilterSlip({ troubles }: { troubles: Troubles }) {
  const options = useQuery(optionsQuery);
  const problems = Object.entries(troubles);
  return (
    <>
      <Slip className="grid-cols-2 md:grid-cols-4 xl:grid-cols-[1.7fr_1fr_1fr_.8fr_.8fr_.75fr_1.15fr_1fr]">
        <Written name="supplier" label="Supplier" troubles={troubles} />
        <Dated name="from" label="Date from" troubles={troubles} />
        <Dated name="to" label="Date to" troubles={troubles} />
        <Written name="least" label="Total from" troubles={troubles} decimal />
        <Written name="most" label="Total to" troubles={troubles} decimal />
        <Chosen name="currency" label="Currency" troubles={troubles}>
          <CurrencyOptions codes={options.data?.currencies ?? []} />
        </Chosen>
        <Chosen name="state" label="State" troubles={troubles}>
          {Object.entries(INVOICE_STATUS).map(([value, { text }]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </Chosen>
        <Chosen name="type" label="Type" troubles={troubles}>
          {Object.entries(TYPES).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </Chosen>
      </Slip>
      {problems.map(([name, text]) => (
        <p key={name} id={`${name}-problem`} className="flex items-start gap-1.5 text-wrong">
          <CircleAlert aria-hidden size={15} strokeWidth={2} className="mt-0.5 shrink-0" />
          {text}
        </p>
      ))}
    </>
  );
}

function boxOf({ name, label, troubles }: Box) {
  return { label, htmlFor: `filter-${name}`, tone: troubles[name] ? "wrong" : "plain" } as const;
}

function inputOf({ name, troubles }: Box) {
  const wrong = Boolean(troubles[name]);
  return {
    id: `filter-${name}`,
    "aria-invalid": wrong || undefined,
    "aria-describedby": wrong ? `${name}-problem` : undefined,
  };
}

function Written({ decimal = false, ...box }: Box & { decimal?: boolean }) {
  const [text, setText] = useTypedState(box.name);
  return (
    <SlipBox {...boxOf(box)}>
      <input
        {...inputOf(box)}
        type="text"
        inputMode={decimal ? "decimal" : undefined}
        autoComplete="off"
        maxLength={200}
        placeholder="Any"
        value={text}
        onChange={(event) => setText(event.target.value)}
        className={cx(slipInput, decimal && "figures")}
      />
    </SlipBox>
  );
}

function Dated(box: Box) {
  const [text, setText] = useTypedState(box.name);
  return (
    <SlipBox {...boxOf(box)}>
      <input
        {...inputOf(box)}
        type="date"
        value={text}
        onChange={(event) => setText(event.target.value)}
        className={cx(slipInput, "figures", !text && "text-ink!")}
      />
    </SlipBox>
  );
}

function Chosen({ children, ...box }: Box & { children: ReactNode }) {
  const [params, setParams] = useQueryState();
  const value = params.get(box.name) ?? "";
  return (
    <SlipBox {...boxOf(box)}>
      <select
        {...inputOf(box)}
        value={value}
        onChange={(event) => setParams({ [box.name]: event.target.value })}
        className={cx(slipInput, slipSelect, !value && "text-ink!")}
      >
        <option value="">Any</option>
        {children}
      </select>
    </SlipBox>
  );
}
