import type { Metadata } from "next";
import { ReviewScreen } from "@/features/review/review-screen";

export const metadata: Metadata = { title: "Review" };

export default async function InvoicePage({ params }: PageProps<"/review/[id]">) {
  const { id } = await params;
  return <ReviewScreen id={id} />;
}
