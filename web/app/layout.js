import { GeistSans } from 'geist/font/sans';
import { GeistMono } from 'geist/font/mono';
import { ThemeProvider } from 'next-themes';
import { TooltipProvider } from '@/components/ui/tooltip';
import './globals.css';

const description = 'Support calls in the customer\'s language: Gemini translates both sides out loud, checks the CRM and writes the wrap-up.';

// Link previews (WhatsApp, Slack, X) need absolute image URLs, hence metadataBase.
// The card images are app/opengraph-image.png and app/customer/opengraph-image.png.
export const metadata = {
  metadataBase: new URL('https://anuvadh.vercel.app'),
  title: 'Anuvadh',
  description,
  openGraph: { siteName: 'Anuvadh', title: 'Anuvadh', description, type: 'website' },
  twitter: { card: 'summary_large_image' },
};

export default function RootLayout({ children }) {
  return <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`} suppressHydrationWarning>
    <body className="min-h-dvh font-sans">
      <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
        <TooltipProvider delayDuration={600}>{children}</TooltipProvider>
      </ThemeProvider>
    </body>
  </html>;
}
