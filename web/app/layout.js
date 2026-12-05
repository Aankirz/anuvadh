import { GeistSans } from 'geist/font/sans';
import { GeistMono } from 'geist/font/mono';
import { ThemeProvider } from 'next-themes';
import { TooltipProvider } from '@/components/ui/tooltip';
import './globals.css';

export const metadata = {
  title: 'Anuvadh',
  description: 'Live voice support with an AI agent beside every call.',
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
