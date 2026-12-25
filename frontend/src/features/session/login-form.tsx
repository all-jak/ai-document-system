"use client";

import { LogIn } from "lucide-react";
import type { Route } from "next";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useId, useState, useTransition } from "react";
import { Button } from "@/components/button";
import { ProblemNote } from "@/components/problem-note";
import { Slip, SlipBox, slipInput } from "@/components/slip";
import { api, call } from "@/lib/api/client";

/** On the page for signing in, which leads on to the page that was asked for. */
export function LoginForm({ next }: { next: string }) {
  const router = useRouter();
  return <Credentials onSignedIn={() => router.replace(next as Route)} />;
}

export function Credentials({
  email,
  onSignedIn,
  children,
}: {
  /** Of the only person who can sign in here. */
  email?: string | null;
  onSignedIn: () => void;
  /** What can be done instead. */
  children?: ReactNode;
}) {
  const id = useId();
  const [error, setError] = useState<unknown>(null);
  const [busy, start] = useTransition();

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { email: String(form.get("email")), password: String(form.get("password")) };
    start(async () => {
      try {
        await call(api.POST("/v1/auth/login", { body }));
        setError(null);
        onSignedIn();
      } catch (problem) {
        setError(problem);
      }
    });
  }

  return (
    // "post" is for a press before the script is there: the password must not get into the address.
    <form method="post" onSubmit={signIn} className="flex flex-col gap-4">
      {error !== null && <ProblemNote error={error} />}
      <Slip>
        <SlipBox label="Email" htmlFor={`${id}-email`}>
          <input
            id={`${id}-email`}
            name="email"
            type="email"
            autoComplete="username"
            required
            defaultValue={email ?? undefined}
            readOnly={Boolean(email)}
            // biome-ignore lint/a11y/noAutofocus: signing in is all that can be done here
            autoFocus={!email}
            className={slipInput}
          />
        </SlipBox>
        <SlipBox label="Password" htmlFor={`${id}-password`}>
          <input
            id={`${id}-password`}
            name="password"
            type="password"
            autoComplete="current-password"
            required
            // biome-ignore lint/a11y/noAutofocus: signing in is all that can be done here
            autoFocus={Boolean(email)}
            className={slipInput}
          />
        </SlipBox>
      </Slip>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" look="solid" icon={LogIn} busy={busy}>
          Sign in
        </Button>
        {children}
      </div>
    </form>
  );
}
