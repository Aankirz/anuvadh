'use client';

import { useEffect, useState } from 'react';
import { request } from '@/lib/api';

// The company the desk is working for. Chosen on the support desk; Insights and the CRM open on the same one.
const STORAGE = 'anuvadh-enterprise';
export const DEFAULT_ENTERPRISE = 'swiggy';

export const savedEnterprise = () => localStorage.getItem(STORAGE) || DEFAULT_ENTERPRISE;
export const saveEnterprise = id => localStorage.setItem(STORAGE, id);

/** @returns {object | null} the company with this id, else the first one */
export const findEnterprise = (enterprises, id) => enterprises?.find(row => row.id === id) ?? enterprises?.[0] ?? null;

/** Words for one company's records: "Order"/"Claim", its refund and escalation buttons. Food wording when unknown. */
export const labelsOf = enterprise => enterprise?.labels ?? {
  record: 'Order', records: 'Orders', item: 'Item', refund: 'Initiate refund', refund_done: 'Refund pending review',
  refund_checks: ['I verified the delivery is missing', 'I verified the payment and amount'],
  escalate: 'Escalate to supervisor', refund_outcome: 'Refund requested',
};

export const isInsurance = enterprise => enterprise?.industry === 'Health insurance';

/** The companies from /api/config and the one picked in this browser (for pages without a call). */
export function useEnterprises() {
  const [enterprises, setEnterprises] = useState(null);
  const [selected, setSelected] = useState(null);
  useEffect(() => {
    setSelected(savedEnterprise());
    request('/config').then(config => setEnterprises(config.enterprises)).catch(() => setEnterprises([]));
  }, []);
  function select(id) {
    saveEnterprise(id);
    setSelected(id);
  }
  const enterprise = selected && enterprises ? findEnterprise(enterprises, selected) : null;
  return { enterprises, enterprise, select };
}
