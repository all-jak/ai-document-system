import type { Metadata } from "next";
import { PairScreen } from "@/features/cross-check/pair-screen";

export const metadata: Metadata = { title: "Side by side" };

export default async function PairPage({ params }: PageProps<"/cross-check/[id]/pair">) {
  const { id } = await params;
  return <PairScreen key={id} id={id} />;
}
