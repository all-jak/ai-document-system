import type { Metadata } from "next";
import { ReviewStart } from "@/features/review/review-start";

export const metadata: Metadata = { title: "Review" };

export default function ReviewPage() {
  return <ReviewStart />;
}
