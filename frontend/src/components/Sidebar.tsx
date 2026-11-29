"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { FileSearch, GitCompare, MessageSquare } from "lucide-react";

const LINKS = [
  { href: "/", label: "Analyzer", icon: FileSearch },
  { href: "/interview", label: "Luyện phỏng vấn", icon: MessageSquare },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex shrink-0 flex-col border-b border-slate-200 bg-white px-4 py-4 lg:min-h-dvh lg:border-b-0 lg:border-r">
      <Link href="/" className="flex items-center gap-2 text-sm font-semibold">
        <span className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-600 text-[11px] text-white">
          JM
        </span>
        JobMatch
      </Link>

      <nav
        className="mt-4 flex gap-1 overflow-x-auto lg:mt-6 lg:flex-col lg:overflow-visible"
        aria-label="Chức năng chính"
      >
        {LINKS.map(({ href, label, icon: Icon }) => {
          const active = pathname === href;
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm ${
                active
                  ? "bg-indigo-50 font-medium text-indigo-700"
                  : "text-slate-600 hover:bg-slate-50"
              }`}
            >
              <Icon size={16} aria-hidden />
              {label}
            </Link>
          );
        })}
        <span
          className="flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm text-slate-400"
          title="Kế hoạch tuần 11"
        >
          <GitCompare size={16} aria-hidden />
          So sánh JD · sắp có
        </span>
      </nav>

      <p className="mt-6 hidden text-xs leading-5 text-slate-400 lg:mt-auto lg:block">
        PhoBERT-base fine-tune (Proj 1) · entity F1 0.6711 · ONNX 12.2 ms
      </p>
    </aside>
  );
}
