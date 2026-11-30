import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import type { Metadata } from "next";

import { THEME_BOOT } from "@/components/theme-toggle";

import "./globals.css";

export const metadata: Metadata = {
  title: "Switchboard: AI agents that ask before they act",
  description: "Connect AI agents to your company's systems. Every action that changes data waits for a person to approve it.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`h-full ${GeistSans.variable} ${GeistMono.variable}`} suppressHydrationWarning>
      <head>
        {/* Applies the saved theme before first paint. Static string, no user input. */}
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
      </head>
      <body className="min-h-full">{children}</body>
    </html>
  );
}
