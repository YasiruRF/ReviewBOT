"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/repositories", label: "Repositories" },
  { href: "/providers", label: "AI Providers" },
  { href: "/reviews", label: "Review History" },
  { href: "/settings", label: "Settings" },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="w-60 shrink-0 border-r border-zinc-800 bg-zinc-950 px-4 py-6 flex flex-col justify-between">
      <div>
        <div className="mb-8 px-2">
          <div className="text-lg font-semibold tracking-tight text-zinc-100">ReviewBot</div>
          <div className="text-xs text-zinc-400">BYOK AI Code Review</div>
        </div>
        <nav className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`block rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-zinc-800 text-zinc-100"
                    : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
      <div className="px-2 text-xs text-zinc-500">
        GitHub App &middot; Non-invasive
      </div>
    </aside>
  );
}
