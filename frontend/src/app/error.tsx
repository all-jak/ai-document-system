"use client";

import { RotateCw } from "lucide-react";
import { Button } from "@/components/button";

export default function Failed({ retry }: { error: unknown; retry: () => void }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-lg flex-col items-start justify-center gap-4 px-6">
      <h1 className="font-semibold text-2xl">This page can’t be shown</h1>
      <p>
        The server that holds the documents isn’t answering. Nothing you saved is lost. Try again in
        a minute, and tell your administrator if it stays like this.
      </p>
      <Button look="solid" icon={RotateCw} onClick={retry}>
        Try again
      </Button>
    </main>
  );
}
