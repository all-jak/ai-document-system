import { CSPProvider } from "@base-ui/react/csp-provider";
import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import { fonts } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AI Doc System", template: "%s · AI Doc System" },
  description: "Reads invoices, checks them, and shows what needs a person.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#a3e0d1", colorScheme: "light" };

export default async function RootLayout({ children }: LayoutProps<"/">) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" className={fonts}>
      <body>
        <CSPProvider nonce={nonce}>{children}</CSPProvider>
      </body>
    </html>
  );
}
