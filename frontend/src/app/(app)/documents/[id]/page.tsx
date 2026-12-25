import type { Metadata } from "next";
import { DocumentScreen } from "@/features/documents/document-screen";

export const metadata: Metadata = { title: "File" };

export default async function DocumentPage({ params }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  return <DocumentScreen key={id} id={id} />;
}
