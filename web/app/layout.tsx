import type { Metadata } from "next";
import { Instrument_Serif } from "next/font/google";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { GeistSerifRegular } from "geist/font/serif";
import { THEME_SCRIPT } from "@/components/theme-toggle";
import { STRIP_EXTENSION_ATTRS_SCRIPT } from "@/lib/extension-attrs";
import { Providers } from "./providers";
import "./globals.css";

// Only the logo uses this one.
const logo = Instrument_Serif({ variable: "--font-logo-face", subsets: ["latin"], weight: "400", style: "italic" });

export const metadata: Metadata = {
  title: "Relay",
  description: "Governed HR workflow console",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${GeistSans.variable} ${GeistMono.variable} ${GeistSerifRegular.variable} ${logo.variable}`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
        {process.env.NODE_ENV === "development" && (
          <script dangerouslySetInnerHTML={{ __html: STRIP_EXTENSION_ATTRS_SCRIPT }} />
        )}
      </head>
      <body className="antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
