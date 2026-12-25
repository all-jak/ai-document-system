import { FileImage, FileSpreadsheet, FileText } from "lucide-react";
import type { FileKind } from "@/lib/api/types";
import { cx } from "@/lib/cx";

const ICONS = {
  pdf: FileText,
  image: FileImage,
  spreadsheet: FileSpreadsheet,
  csv: FileSpreadsheet,
} as const;

export function FileIcon({
  kind,
  size = 17,
  className,
}: {
  kind: FileKind;
  size?: number;
  className?: string;
}) {
  const Icon = ICONS[kind];
  return (
    <Icon
      aria-hidden
      size={size}
      strokeWidth={1.7}
      className={cx("shrink-0 text-ink", className)}
    />
  );
}
