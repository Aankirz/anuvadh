'use client';

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

/** Which company's calls or records the page shows. */
export function EnterpriseSwitch({ enterprises, value, onChange }) {
  if (!enterprises?.length || !value) return null;
  return <Select value={value} onValueChange={onChange}>
    <SelectTrigger aria-label="Company" size="sm" className="h-8 w-[9.5rem] text-xs sm:w-[13rem]"><SelectValue /></SelectTrigger>
    <SelectContent position="popper" sideOffset={6}>
      {enterprises.map(row => <SelectItem key={row.id} value={row.id}>
        <span className="flex items-center gap-2">
          <span aria-hidden="true" className="size-2 rounded-full" style={{ backgroundColor: row.accent }} />{row.name}
        </span>
      </SelectItem>)}
    </SelectContent>
  </Select>;
}
