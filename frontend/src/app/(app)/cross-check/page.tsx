import type { Metadata } from "next";
import { CrossCheckScreen } from "@/features/cross-check/cross-check-screen";

export const metadata: Metadata = { title: "Cross-check" };

export default function CrossCheckPage() {
  return <CrossCheckScreen />;
}
