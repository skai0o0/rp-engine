import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RP Workbench — Bàn nhập vai",
  description: "Theo dõi câu chuyện, sắp xếp hành động và kiểm tra trạng thái cảnh trong RP Engine.",
  icons: { icon: "/icon.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="vi"><body>{children}</body></html>;
}
