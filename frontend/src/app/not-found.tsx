import type { Metadata } from "next";
import Link from "next/link";
import { buttonClass } from "@/components/button";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-lg flex-col items-start justify-center gap-4 px-6">
      <h1 className="font-semibold text-2xl">There is no page at this address</h1>
      <p>The link may be old, or the address has a typing mistake in it.</p>
      <Link href="/" className={buttonClass({ look: "solid" })}>
        Go to the inbox
      </Link>
    </main>
  );
}
