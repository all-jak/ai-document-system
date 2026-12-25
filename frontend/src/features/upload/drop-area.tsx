"use client";

import { Upload } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { useRights } from "@/features/session/me";
import { droppedFiles } from "./dropped";
import { useUploads } from "./uploads";

/** Lets files be dropped anywhere in the window. */
export function DropArea({ children }: { children: ReactNode }) {
  const { review: may } = useRights();
  const { add } = useUploads();
  const router = useRouter();
  const path = usePathname();
  const [over, setOver] = useState(false);

  useEffect(() => {
    if (!may) return;
    // Moving across the page enters and leaves every element on the way.
    let depth = 0;
    const carriesFiles = (event: DragEvent) => event.dataTransfer?.types.includes("Files");

    function enter(event: DragEvent) {
      if (!carriesFiles(event)) return;
      depth += 1;
      setOver(true);
    }
    function leave(event: DragEvent) {
      if (!carriesFiles(event)) return;
      depth -= 1;
      if (depth <= 0) setOver(false);
    }
    function move(event: DragEvent) {
      if (carriesFiles(event)) event.preventDefault();
    }
    async function drop(event: DragEvent) {
      if (!event.dataTransfer || !carriesFiles(event)) return;
      event.preventDefault();
      depth = 0;
      setOver(false);
      const files = await droppedFiles(event.dataTransfer);
      if (path !== "/") router.push("/");
      await add(files);
    }

    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", move);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", move);
      window.removeEventListener("drop", drop);
    };
  }, [may, add, router, path]);

  return (
    <>
      {children}
      {over && (
        <div className="pointer-events-none fixed inset-3 z-50 grid place-items-center border-2 border-pen border-dashed bg-pen-wash/90">
          <p className="flex items-center gap-3 bg-paper px-6 py-4 font-semibold text-pen text-xl">
            <Upload aria-hidden size={26} /> Let go to upload
          </p>
        </div>
      )}
    </>
  );
}
