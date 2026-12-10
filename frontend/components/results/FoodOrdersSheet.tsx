'use client';

import { ChevronLeft, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { useFoodLiveStatus, useFoodOrderDetails, useFoodOrderList } from '@/hooks/useFoodOrders';
import { formatInr, type FoodOrderRow } from '@/lib/food';
import { closeOrders, useOrdersUi } from '@/lib/ordersUi';
import { orderProblemMessage } from '@/lib/reportText';
import { useSelectedAddressId } from '@/lib/addressStore';
import { Button } from '@/components/ui/Button';
import { Sheet } from '@/components/ui/Sheet';
import { Skeleton } from '@/components/ui/Skeleton';
import sheetStyles from '@/components/ui/Sheet.module.css';
import { AddressPicker } from './AddressPicker';
import { isBadStatus, OrderGroup, OrderListSkeleton, OrderRow, StatusCard, type OrderTone } from './OrderHistory';
import { ReportProblem } from './ReportProblem';
import styles from './instamart.module.css';

// Swiggy's own isActiveOrder decides what is live; the delivery status replaces the order status while it is.
function statusText(o: FoodOrderRow): string {
  return (o.active ? o.deliveryStatus || o.status : o.status) || 'Placed';
}

function OrderList({ orders, onPick }: { orders: FoodOrderRow[]; onPick: (id: string) => void }) {
  if (orders.length === 0) {
    return <p className={styles.none}>No Food orders found for this address. If you ordered to a different address, use Change to check it.</p>;
  }
  const rows = (list: FoodOrderRow[]) => list.map(o => (
    <OrderRow
      key={o.orderId}
      title={o.items || o.restaurant || `Order ${o.orderId}`}
      place={o.items ? o.restaurant : null}
      when={o.orderedTime}
      total={o.total}
      status={statusText(o)}
      tone={isBadStatus(statusText(o)) ? 'bad' : o.active ? 'live' : 'done'}
      onOpen={() => onPick(o.orderId)}
    />
  ));
  const active = orders.filter(o => o.active);
  const past = orders.filter(o => !o.active);
  return (
    <>
      <OrderGroup label="In progress" empty={active.length === 0}>{rows(active)}</OrderGroup>
      <OrderGroup label="Past orders" empty={past.length === 0}>{rows(past)}</OrderGroup>
    </>
  );
}

function LiveStatus({ order }: { order: FoodOrderRow | null }) {
  const live = useFoodLiveStatus(order);
  const d = live.delivery;
  const t = live.tracking;
  const past = order ? !order.active : false;

  let title = order?.deliveryStatus || order?.status || 'Placed';
  let sub: string | null = null;
  let ended = past;
  let bad = isBadStatus(title);
  if (d) {
    title = d.delivered ? 'Delivered' : d.cancelled ? 'Cancelled' : d.statusText || title;
    sub = d.terminal ? null : d.minutesLeft !== null ? (d.minutesLeft <= 1 ? 'Arriving any moment' : `Arriving in about ${d.minutesLeft} min`) : d.etaText;
    ended = d.terminal;
    bad = d.cancelled;
  }
  if (t && !d?.terminal) {
    title = t.title || title;
    sub = t.subtitle || t.etaText || sub;
  }
  const tone: OrderTone = bad ? 'bad' : ended ? 'done' : 'live';

  return (
    <StatusCard tone={tone} ended={ended} title={title} sub={sub} progress={t?.progress ?? null}>
      {live.notes.map(n => <p key={n} className={styles.meta}>{n}</p>)}
      {live.failed && <p className={styles.couponWhy}>Live updates paused. Reopen this screen to refresh.</p>}
    </StatusCard>
  );
}

function Details({ orderId, order }: { orderId: string; order: FoodOrderRow | null }) {
  const { details, error, loading } = useFoodOrderDetails(orderId);
  if (loading) return <div aria-busy="true"><Skeleton height={96} /></div>;
  if (error) return <p className={styles.couponWhy}>{error}</p>;
  if (details?.available) {
    const d = details;
    return (
      <div>
        {d.restaurant.name && <p className={styles.address}>From <strong>{[d.restaurant.name, d.restaurant.area].filter(Boolean).join(' · ')}</strong></p>}
        <p className={styles.sectionLabel}>Items</p>
        {d.items.map((i, idx) => (
          <div className={styles.cartItem} key={`${i.name}-${idx}`}>
            <div className={styles.info}>
              <p className={styles.name}>{i.name || 'Item'}</p>
              {(i.quantity !== null || i.options.length > 0) && <p className={styles.meta}>{[i.quantity !== null ? `Qty ${i.quantity}` : null, ...i.options].filter(Boolean).join(' · ')}</p>}
            </div>
            {i.price !== null && <span className={styles.lineTotal}>{formatInr(i.price)}</span>}
          </div>
        ))}
        <div className={styles.bill}>
          {d.charges.map(c => <div className={styles.billRow} key={c.label}><span>{c.label}</span><span>{c.value}</span></div>)}
          {d.coupon && d.coupon.discount ? <div className={styles.billRow}><span>Coupon {d.coupon.code}</span><span>−{formatInr(d.coupon.discount)}</span></div> : null}
          <div className={styles.billTotal}><span>Total</span><span>{d.total !== null ? formatInr(d.total) : order?.total ?? ''}</span></div>
        </div>
        {d.paymentMethod && <p className={styles.payment}>Paid by <strong>{d.paymentMethod}</strong></p>}
        {d.cancelHelp && <p className={styles.hint} style={{ textAlign: 'left' }}>{d.cancelHelp}</p>}
      </div>
    );
  }
  // Details not available: show what the order list already told us.
  return (
    <div>
      {order?.items && (<><p className={styles.sectionLabel}>Items</p><p className={styles.meta}>{order.items}</p></>)}
      {order?.total && <div className={styles.billTotal}><span>Total</span><span>{order.total}</span></div>}
      <p className={styles.hint}>{details && !details.available ? details.message : ''}</p>
    </div>
  );
}

function Panel({ initialOrderId, initialAddressId, onClose }: { initialOrderId: string | null; initialAddressId: string | null; onClose: () => void }) {
  const selected = useSelectedAddressId();
  const [addressId, setAddressId] = useState<string | null>(initialAddressId ?? selected);
  const [addressOpen, setAddressOpen] = useState(false);
  const [viewId, setViewId] = useState<string | null>(initialOrderId);
  const list = useFoodOrderList(true, addressId, initialOrderId);
  const order = viewId ? list.orders?.find(o => o.orderId === viewId) ?? null : null;

  if (addressOpen) {
    return (
      <AddressPicker
        currentId={list.address?.id ?? addressId}
        onBack={() => setAddressOpen(false)}
        onChoose={id => { setAddressOpen(false); setViewId(null); setAddressId(id); }}
      />
    );
  }

  return (
    <>
      {/* Dynamic (toggles with viewId), so rendered as plain content reusing Sheet's header classes — see the same
          note in InstamartOrdersSheet.tsx. */}
      <div className={sheetStyles.header}>
        {viewId && <button type="button" className={styles.backBtn} onClick={() => setViewId(null)}><ChevronLeft aria-hidden /> All orders</button>}
        <h2 className={sheetStyles.title}>{viewId ? (order && (order.items || order.restaurant)) || `Order ${viewId}` : 'Your Food orders'}</h2>
        <p className={sheetStyles.subtitle}>{viewId ? 'Live status and details' : 'Track an order or look back at past ones'}</p>
      </div>

      {list.error && !list.orders ? (
        <div className={styles.centered}>
          <p className={styles.outcomeBody}>{list.error}</p>
          <Button onClick={list.reload}>Try again</Button>
          <ReportProblem product="food" input={{ tool: 'get_food_orders', errorMessage: list.error, flow: 'Opening my Food orders in the app', context: addressId ? { addressId } : {} }} />
        </div>
      ) : viewId ? (
        <>
          {list.loading && !order ? (
            <div aria-busy="true"><Skeleton height={96} /></div>
          ) : order ? (
            <LiveStatus order={order} />
          ) : (
            <StatusCard tone="live" title="Just placed" sub="It can take a moment to show up in your orders.">
              <button type="button" className={styles.linkBtn} onClick={list.reload}><RefreshCw style={{ width: 13, height: 13, verticalAlign: '-2px' }} /> Refresh</button>
            </StatusCard>
          )}
          <Details orderId={viewId} order={order} />
          <ReportProblem
            product="food"
            label="Report a problem with this order"
            input={{
              tool: order?.active ? 'get_food_delivery_status' : 'get_food_order_details',
              errorMessage: orderProblemMessage(viewId),
              flow: 'Viewing the order in the app',
              context: { orderId: viewId, ...(list.address?.id ?? addressId ? { addressId: (list.address?.id ?? addressId) as string } : {}) },
            }}
          />
        </>
      ) : list.loading ? (
        <OrderListSkeleton />
      ) : (
        <>
          {list.address && (
            <p className={styles.address}>
              Showing orders for <strong>{list.address.label}</strong>, {list.address.addressLine}{' '}
              <button type="button" className={styles.linkBtn} onClick={() => setAddressOpen(true)}>Change</button>
            </p>
          )}
          <OrderList orders={list.orders ?? []} onPick={setViewId} />
        </>
      )}

      <Button variant="quiet" className={styles.actionGap} onClick={onClose}>Close</Button>
    </>
  );
}

// Food order history + live tracking + details, reachable from the order-placed screen (and the header once the
// flow is on). Phase 3 (2026-09): now components/ui/Sheet — follows the light/dark toggle instead of the old
// hardcoded-dark styling, and picks up swipe-to-close/Escape-to-close for free (this sheet never had either before).
export function FoodOrdersSheet() {
  const ui = useOrdersUi();
  const isOpen = ui.open && ui.kind === 'food';
  return (
    <Sheet open={isOpen} onClose={closeOrders} ariaLabel="Your Food orders" drag>
      {/* keyed by session: every open starts from a fresh list/order view */}
      <Panel key={ui.session} initialOrderId={ui.orderId} initialAddressId={ui.addressId} onClose={closeOrders} />
    </Sheet>
  );
}
