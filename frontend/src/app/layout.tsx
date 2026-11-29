import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { ApiStatus } from "@/components/ApiStatus";
import { Sidebar } from "@/components/Sidebar";
import "./globals.css";

const inter = Inter({
  subsets: ["latin", "vietnamese"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "JobMatch — phân tích gap CV ↔ tin tuyển dụng",
  description:
    "Skill gap analysis chạy bằng PhoBERT NER tự train, câu hỏi phỏng vấn sinh bởi Gemini.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" className={inter.variable}>
      <body>
        <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
          <Sidebar />
          <div className="flex min-w-0 flex-col">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-6 py-3">
              <p className="text-sm text-slate-500">
                CV ↔ job description · gap analysis + interview prep
              </p>
              <ApiStatus />
            </header>
            <main className="min-w-0 flex-1 px-6 py-6">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
