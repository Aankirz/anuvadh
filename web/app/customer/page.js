import CustomerCall from '@/components/desk/customer-call';

const description = 'Tap the link to join the call and talk to us in your own language.';

export const metadata = {
  title: 'Join your support call',
  description,
  openGraph: { siteName: 'Support powered by Anuvadh', title: 'Join your support call', description },
};

export default function CustomerPage() {
  return <CustomerCall />;
}
