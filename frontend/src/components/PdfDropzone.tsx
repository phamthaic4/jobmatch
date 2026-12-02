"use client";

import { useId } from "react";
import { MAX_DOCUMENT_BYTES } from "@/lib/types";

const DOCUMENT_LIMIT_MIB = MAX_DOCUMENT_BYTES / (1024 * 1024);

export function documentSelectionError(files: File[]): string | null {
  if (files.length !== 1) return "Vui lòng chọn đúng một tệp PDF, JPG hoặc PNG.";
  const file = files[0];
  const pdf = /\.pdf$/i.test(file.name);
  const image = /\.(jpe?g|png)$/i.test(file.name);
  const allowedType = ["", "application/pdf", "application/octet-stream", "image/jpeg", "image/png"];
  const type = file.type.toLowerCase();
  if (!file.name.trim() || (!pdf && !image) || !allowedType.includes(type)) {
    return "Chỉ hỗ trợ tệp PDF, JPG, JPEG hoặc PNG. Vui lòng chọn lại.";
  }
  const expectedType = pdf ? "application/pdf" : /\.png$/i.test(file.name) ? "image/png" : "image/jpeg";
  if (type && type !== "application/octet-stream" && type !== expectedType) {
    return "Phần mở rộng và loại tệp không khớp. Vui lòng chọn đúng PDF, JPG hoặc PNG.";
  }
  if (file.size === 0) return "Tệp đang trống. Vui lòng chọn tệp khác.";
  if (file.size > MAX_DOCUMENT_BYTES) return `Tệp vượt quá ${DOCUMENT_LIMIT_MIB} MiB. Vui lòng chọn tệp nhỏ hơn.`;
  return null;
}

export function PdfDropzone({ onFiles, busy }: {
  onFiles: (files: File[]) => void;
  busy: boolean;
}) {
  const id = useId();
  return (
    <div className="mb-3 min-w-0 rounded-lg border border-dashed border-indigo-200 bg-indigo-50/50 p-3"
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => { event.preventDefault(); onFiles(Array.from(event.dataTransfer.files)); }}>
      <label htmlFor={id} className="block text-sm font-medium text-indigo-800">
        Tải CV PDF/JPG/PNG hoặc kéo thả vào đây
      </label>
      <p id={`${id}-help`} className="my-2 text-xs text-slate-600">
        Một tệp tối đa {DOCUMENT_LIMIT_MIB} MiB / 8000 ký tự; PDF tối đa 20 trang, ảnh tối đa 16 triệu pixel.
        Ảnh và PDF scan cần máy chủ bật OCR; bạn vẫn có thể dán văn bản bên dưới.
        {busy ? " Đang đọc tài liệu và bóc kỹ năng trong một yêu cầu…" : " Tải lên chỉ tạo bản xem trước, chưa tính điểm."}
      </p>
      <input id={id} type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
        aria-describedby={`${id}-help`}
        className="block w-full min-w-0 text-xs text-slate-600 file:mr-2 file:rounded file:border-0 file:bg-indigo-100 file:px-3 file:py-2 file:text-indigo-800"
        onChange={(event) => {
          const files = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = "";
          if (files.length) onFiles(files);
        }} />
    </div>
  );
}
