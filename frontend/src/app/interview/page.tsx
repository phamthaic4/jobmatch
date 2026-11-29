import type { Metadata } from "next";
import { InterviewPanel } from "@/components/InterviewPanel";

export const metadata: Metadata = {
  title: "Luyện phỏng vấn — JobMatch",
  description: "Câu hỏi phỏng vấn Gemini sinh từ gap kỹ năng giữa CV và tin tuyển dụng.",
};

export default function InterviewPage() {
  return <InterviewPanel />;
}
