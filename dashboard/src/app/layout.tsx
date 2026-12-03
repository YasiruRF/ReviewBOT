import type { Metadata } from "next";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "ReviewBot — AI Code Review Platform",
  description: "Provider-independent, BYOK automated GitHub Pull Request reviews.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen flex bg-zinc-950 text-zinc-100 antialiased">
        <Sidebar />
        <main className="flex-1 overflow-y-auto p-8 max-w-6xl">{children}</main>
      </body>
    </html>
  );
}
