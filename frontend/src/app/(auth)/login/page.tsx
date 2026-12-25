import type { Metadata } from "next";
import { Logo } from "@/components/logo";
import { InkKey } from "@/features/session/ink-key";
import { LoginForm } from "@/features/session/login-form";
import { safeNext } from "@/features/session/next";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { next } = await searchParams;
  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)]">
      <section className="order-2 flex flex-col justify-between gap-12 bg-rail px-6 py-10 sm:px-12 lg:order-none lg:px-16 lg:py-14">
        <p className="hidden items-center gap-2.5 font-semibold text-xl lg:flex">
          <Logo size={32} /> AI Doc System
        </p>
        <InkKey />
        <p className="max-w-sm text-ink-strong">
          Accounts are made by the administrator of this installation. Ask them if you need one or
          have lost your password.
        </p>
      </section>
      <section className="flex flex-col justify-center px-6 py-12 sm:px-12 lg:px-16">
        <div className="w-full max-w-sm">
          <p className="mb-10 flex items-center gap-2.5 font-semibold text-xl lg:hidden">
            <Logo size={32} /> AI Doc System
          </p>
          <h1 className="font-semibold text-2xl">Sign in</h1>
          <p className="mt-1 mb-6 text-ink-strong">
            AI Doc System reads invoices, checks them, and shows you the ones that need a person.
          </p>
          <LoginForm next={safeNext(next)} />
        </div>
      </section>
    </main>
  );
}
