import CustomerCall from '@/components/desk/customer-call';

const description = 'Tap the link to join the call and talk to us in your own language.';

export const metadata = {
  title: 'Call QuickBite Support',
  description,
  openGraph: { siteName: 'QuickBite Support', title: 'Join your QuickBite support call', description },
};

export default function CustomerPage() {
  return <CustomerCall />;
}
