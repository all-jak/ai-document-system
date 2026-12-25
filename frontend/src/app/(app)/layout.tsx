import type { Route } from "next";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { loginPath } from "@/features/session/next";
import { currentUser } from "@/features/session/server";
import { App } from "@/features/shell/app";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  const me = await currentUser();
  if (!me) redirect(loginPath((await headers()).get("x-path") ?? "/") as Route);
  return <App me={me}>{children}</App>;
}
