'use client';

// Every primitive in every state. Served by `next dev` only: the ".dev.tsx" extension is a route only in development
// (next.config.js), so this page is not part of a production build.
import { Check, Package, Trash2, X } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Chip } from '@/components/ui/Chip';
import { EmptyState } from '@/components/ui/EmptyState';
import { Icon } from '@/components/ui/Icon';
import { IconButton } from '@/components/ui/IconButton';
import { ListRow } from '@/components/ui/ListRow';
import { SegmentedTabs } from '@/components/ui/SegmentedTabs';
import { Sheet } from '@/components/ui/Sheet';
import { Skeleton } from '@/components/ui/Skeleton';
import { Stepper } from '@/components/ui/Stepper';
import { Toast, useToastQueue } from '@/components/ui/Toast';

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={{ display: 'grid', gap: 'var(--space-3)' }} data-section={title}>
      <h2 style={{ fontSize: 'var(--text-lg)' }}>{title}</h2>
      {children}
    </section>
  );
}
const row = { display: 'flex', flexWrap: 'wrap', gap: 'var(--space-2)', alignItems: 'center' } as const;
const thumb = <span style={{ display: 'grid', placeItems: 'center', width: 48, height: 48, borderRadius: 'var(--radius-sm)', background: 'var(--bg-secondary)', color: 'var(--text-muted)' }}><Icon icon={Package} size="md" /></span>;

export default function UiGallery() {
  const [veg, setVeg] = useState(true);
  const [jain, setJain] = useState(false);
  const [added, setAdded] = useState(0);
  const [quantity, setQuantity] = useState(1);
  const [tab, setTab] = useState('order');
  const [sheet, setSheet] = useState<null | 'plain' | 'long' | 'locked'>(null);
  const [loading, setLoading] = useState(false);
  const toasts = useToastQueue();

  return (
    <main style={{ maxWidth: 480, margin: '0 auto', padding: 'var(--space-5)', display: 'grid', gap: 'var(--space-8)' }}>
      <h1 style={{ fontSize: 'var(--text-3xl)' }}>Primitives</h1>

      <Section title="Button">
        <Button>Primary</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="quiet">Quiet</Button>
        <Button variant="ghost">Ghost</Button>
        <Button loading={loading} onClick={() => { setLoading(true); setTimeout(() => setLoading(false), 1500); }}>Press for loading</Button>
        <Button loading>Loading</Button>
        <Button disabled>Disabled</Button>
        <div style={row}><Button size="sm" fullWidth={false}>Small</Button><Button size="sm" variant="secondary" fullWidth={false} disabled>Small disabled</Button></div>
      </Section>

      <Section title="IconButton">
        <div style={row}><IconButton label="Close" icon={X} /><IconButton label="Remove" icon={Trash2} /><IconButton label="Remove (disabled)" icon={Trash2} disabled /></div>
      </Section>

      <Section title="Chip">
        <div style={row}><Chip selected={veg} onClick={() => setVeg(v => !v)}>Veg</Chip><Chip selected={jain} onClick={() => setJain(v => !v)}>Jain</Chip><Chip selected={false} onClick={() => {}} disabled>Disabled</Chip></div>
      </Section>

      <Section title="Stepper">
        <ul>
          <ListRow leading={thumb} title="Fresh Cream" meta="250 ml. Starts as Add" trailing={<Stepper value={added} max={3} onChange={setAdded} label="Fresh Cream" addLabel="Add" />} />
          <ListRow leading={thumb} title="Malai Paneer" meta="200 g. Between 1 and 5" trailing={<Stepper value={quantity} min={1} max={5} onChange={setQuantity} label="Malai Paneer" />} />
          <ListRow leading={thumb} title="Butter" meta="Disabled" trailing={<Stepper value={2} max={5} onChange={() => {}} label="Butter" disabled />} />
        </ul>
      </Section>

      <Section title="SegmentedTabs">
        <SegmentedTabs label="Dish" value={tab} onChange={setTab} tabs={[{ id: 'order', label: 'Order', content: 'What to order.' }, { id: 'recipe', label: 'Recipe', content: 'How to make it.' }]} />
      </Section>

      <Section title="ListRow">
        <ul>
          <ListRow leading={thumb} title="Malai Paneer" meta="200 g, 1 x ₹150" trailing="₹150" />
          <ListRow title="Tomato" meta="3 medium" />
          <ListRow title="A very long ingredient name that has to wrap onto a second line without pushing the price away" meta="100 g" trailing="₹80" />
        </ul>
      </Section>

      <Section title="Badge">
        <div style={row}><Badge>Staple</Badge><Badge tone="success" icon={Check}>Delivered</Badge><Badge tone="warning">Status unknown</Badge><Badge tone="danger">Cancelled</Badge></div>
      </Section>

      <Section title="Card">
        <Card>Bordered card</Card>
        <Card elevated>Raised card</Card>
      </Section>

      <Section title="Skeleton">
        <p className="caption-text" role="status">Loading your items</p>
        {[0, 1].map(i => (
          <div key={i} style={{ display: 'flex', gap: 'var(--space-3)', alignItems: 'center' }}>
            <Skeleton width={48} height={48} />
            <div style={{ flex: 1, display: 'grid', gap: 'var(--space-2)' }}><Skeleton width="60%" /><Skeleton width="40%" /></div>
            <Skeleton width={40} />
          </div>
        ))}
      </Section>

      <Section title="Toast">
        <div style={row}>
          <Button variant="quiet" fullWidth={false} onClick={() => toasts.push({ message: 'Removed Paneer Tikka', onAction: () => toasts.push({ message: 'Paneer Tikka is back' }) })}>Toast with undo</Button>
          <Button variant="quiet" fullWidth={false} onClick={() => toasts.push({ message: 'Saved' })}>Plain toast</Button>
        </div>
        <Toast toast={toasts.current} onDismiss={toasts.dismiss} />
      </Section>

      <Section title="EmptyState">
        <EmptyState title="No saved recipes yet" body="Tap Save on a recipe to keep it here." action={<Button variant="secondary" fullWidth={false}>Find a recipe</Button>} />
      </Section>

      <Section title="Sheet">
        <Button variant="quiet" onClick={() => setSheet('plain')}>Open plain sheet</Button>
        <Button variant="quiet" onClick={() => setSheet('long')}>Open long sheet with footer</Button>
        <Button variant="quiet" onClick={() => setSheet('locked')}>Open sheet that cannot be dismissed</Button>
        <Sheet open={sheet === 'plain'} onClose={() => setSheet(null)} ariaLabel="Plain sheet" title="Plain sheet" subtitle="As today's sheets look">
          <Button onClick={() => setSheet(null)}>Done</Button>
        </Sheet>
        <Sheet open={sheet === 'long'} onClose={() => setSheet(null)} ariaLabel="Long cart" title="Long cart" subtitle="Only the middle scrolls" closeButton drag
          footer={<><Button onClick={() => setSheet(null)}>Primary action</Button><Button variant="ghost" onClick={() => setSheet(null)}>Edit items</Button></>}>
          <ul>{Array.from({ length: 14 }, (_, i) => <ListRow key={i} leading={thumb} title={`Item ${i + 1}`} meta="1 x ₹80" trailing="₹80" />)}</ul>
        </Sheet>
        <Sheet open={sheet === 'locked'} onClose={() => setSheet(null)} ariaLabel="Locked sheet" title="Placing your order" closeButton drag dismissable={false}>
          <p style={{ marginBottom: 'var(--space-4)' }}>Backdrop, Escape, swipe and the close button do nothing.</p>
          <Button variant="secondary" onClick={() => setSheet(null)}>Leave (gallery only)</Button>
        </Sheet>
      </Section>
    </main>
  );
}
