import { RotateCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';

export function LoadingScreen() {
  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-4 px-4" aria-busy="true" aria-label="Loading">
    <Skeleton className="h-8 w-3/4" /><Skeleton className="h-4 w-full" /><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" />
  </main>;
}

export function ServerError({ message, onRetry }) {
  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col items-start justify-center gap-4 px-4" role="alert">
    <h1 className="text-xl font-semibold tracking-tight">{message}</h1>
    <p className="text-sm text-muted-foreground">Check that the Anuvadh server is running, then try again.</p>
    <Button variant="outline" onClick={onRetry}><RotateCw />Try again</Button>
  </main>;
}
