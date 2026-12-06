'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/** Asks for the support access key, which the support desk, Insights and the CRM page share. */
export function KeyForm({ title, message, action, onSubmit }) {
  const [key, setKey] = useState('');
  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 px-4">
    <div className="flex flex-col gap-2">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="text-sm text-muted-foreground">{message}</p>
    </div>
    <form className="flex flex-col gap-3" onSubmit={event => { event.preventDefault(); onSubmit(key); }}>
      <Label htmlFor="support-key">Support access key</Label>
      <Input id="support-key" type="password" required autoComplete="off" value={key} onChange={event => setKey(event.target.value)} />
      <Button>{action}</Button>
    </form>
  </main>;
}
