import type { Metadata } from "next";
import { Inter, Red_Hat_Display, Red_Hat_Text } from "next/font/google";

import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const redHatDisplay = Red_Hat_Display({
  subsets: ["latin"],
  weight: ["700", "800", "900"],
  variable: "--font-display",
});

const redHatText = Red_Hat_Text({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-text",
});

const title = "LotoIA — Inteligência Estatística Lotofácil";
const description =
  "Cartões de 15 dezenas da Lotofácil pelo WhatsApp, com análise de mais de 3.700 concursos oficiais. Teste grátis por 1 dia.";
// O bot do WhatsApp também manda esta imagem nas boas-vindas (WELCOME_IMAGE_URL).
const preview = { url: "/lotoia-previa.png", width: 1200, height: 630, alt: "LotoIA" };

export const metadata: Metadata = {
  metadataBase: new URL("https://www.lotoia.chat"),
  title,
  description,
  openGraph: { title, description, url: "/", siteName: "LotoIA", locale: "pt_BR", type: "website", images: [preview] },
  twitter: { card: "summary_large_image", title, description, images: [preview.url] },
  icons: {
    icon: [
      { url: "/favicon.png", type: "image/png", sizes: "48x48" },
      { url: "/favicon.ico", sizes: "any" },
      { url: "/icon.png", type: "image/png", sizes: "32x32" },
    ],
    shortcut: "/favicon.png",
    apple: [{ url: "/apple-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR">
      <body
        className={`${inter.variable} ${redHatDisplay.variable} ${redHatText.variable} font-sans antialiased`}
      >
        {children}
      </body>
    </html>
  );
}
