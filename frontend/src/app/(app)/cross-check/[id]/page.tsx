import type { Metadata } from "next";
import { ReportScreen } from "@/features/cross-check/report-screen";

export const metadata: Metadata = { title: "Cross-check" };

export default async function ReportPage({ params }: PageProps<"/cross-check/[id]">) {
  const { id } = await params;
  return <ReportScreen key={id} id={id} />;
}
