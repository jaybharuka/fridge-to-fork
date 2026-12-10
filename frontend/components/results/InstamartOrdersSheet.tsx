'use client';

import { ChevronLeft, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { closeOrders, useOrdersUi } from '@/lib/ordersUi';
import { orderProblemMessage } from '@/lib/reportText';
import { formatInr, isPastOrder, type OrderDetails, type OrderSummary } from '@/lib/instamart';
import { useLiveStatus, useOrderDetails, useOrderList } from '@/hooks/useInstamartOrders';
import { Button } from '@/components/ui/Button';
import { Sheet } from '@/components/ui/Sheet';
import { Skeleton } from '@/components/ui/Skeleton';
import sheetStyles from '@/components/ui/Sheet.module.css';
import { isBadStatus, OrderGroup, OrderListSkeleton, OrderRow, StatusCard, type OrderTone } from './OrderHistory';
import { ReportProblem } from './ReportProblem';
import styles from './instamart.module.css';

function when(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
}

function itemsLine(order: OrderSummary): string {
  const names = order.items.map(i => (i.quantity && i.quantity > 1 ? `${i.name} ×${i.quantity}` : i.name)).filter(Boolean);
  if (names.length === 0) return order.itemCount ? `${order.itemCount} item${order.itemCount === 1 ? '' : 's'}` : '';
  return names.length > 2 ? `${names.slice(0, 2).join(', ')} +${names.length - 2} more` : names.join(', ');
}

// get_orders only returns the last 15 days (per Swiggy's reference), so an empty list means "none recently", not "never".
function OrderList({ orders, onPick }: { orders: OrderSummary[]; onPick: (id: string) => void }) {
  if (orders.length === 0) return <p className={styles.none}>No Instamart orders in the last 15 days.</p>;
  const active = orders.filter(o => !isPastOrder(o.status));
  const past = orders.filter(o => isPastOrder(o.status));
  const rows = (list: OrderSummary[]) => list.map(o => (
    <OrderRow
      key={o.orderId}
      title={itemsLine(o) || `Order ${o.orderId}`}
      when={when(o.createdAt)}
      total={o.totalAmount !== null ? formatInr(o.totalAmount) : null}
      status={o.status}
      tone={isBadStatus(o.status) ? 'bad' : isPastOrder(o.status) ? 'done' : 'live'}
      onOpen={() => onPick(o.orderId)}
    />
  ));
  return (
    <>
      <OrderGroup label="In progress" empty={active.length === 0}>{rows(active)}</OrderGroup>
      <OrderGroup label="Past orders" empty={past.length === 0}>{rows(past)}</OrderGroup>
    </>
  );
}

function LiveStatus({ order }: { order: OrderSummary | null }) {
  const live = useLiveStatus(order);
  const d = live.delivery;
  const past = order ? isPastOrder(order.status) : false;

  let title = order?.status || 'Placed';
  let sub: string | null = order?.estimatedDeliveryTime ? `Estimated delivery ${order.estimatedDeliveryTime}` : null;
  let ended = past;
  let bad = isBadStatus(title);
  if (d) {
    title = d.delivered ? 'Delivered' : d.cancelled ? 'Cancelled' : d.statusText || title;
    sub = d.terminal ? null : d.minutesLeft !== null ? (d.minutesLeft <= 1 ? 'Arriving any moment' : `Arriving in about ${d.minutesLeft} min`) : d.etaText || sub;
    ended = d.terminal;
    bad = d.cancelled;
  } else if (past) {
    sub = null;
  }

  const t = live.tracking;
  if (t && !d?.terminal) {
    title = t.statusMessage || title;
    sub = t.subStatusMessage || t.etaText || sub;
  }
  const tone: OrderTone = bad ? 'bad' : ended ? 'done' : 'live';

  return (
    <StatusCard tone={tone} ended={ended} title={title} sub={sub}>
      {t?.store && <p className={styles.meta}>From {t.store}</p>}
      {t?.paymentMessage && <p className={styles.meta}>{t.paymentMessage}</p>}
      {t?.riderLocation && !d?.terminal && (
        <a className={styles.linkBtn} href={`https://www.google.com/maps?q=${t.riderLocation.lat},${t.riderLocation.lng}`} target="_blank" rel="noopener noreferrer">See rider on map</a>
      )}
      {live.notes.map(n => <p key={n} className={styles.meta}>{n}</p>)}
      {live.failed && <p className={styles.couponWhy}>Live updates paused. Reopen this screen to refresh.</p>}
    </StatusCard>
  );
}

function Details({ orderId, order }: { orderId: string; order: OrderSummary | null }) {
  const { details, error, loading } = useOrderDetails(orderId);
  if (loading) return <div aria-busy="true"><Skeleton height={96} /></div>;
  if (error) return <p className={styles.couponWhy}>{error}</p>;
  const d: OrderDetails | null = details;
  if (d?.available) {
    return (
      <div>
        <p className={styles.sectionLabel}>Items</p>
        {d.items.map((i, idx) => (
          <div className={styles.cartItem} key={`${i.name}-${idx}`}>
            <div className={styles.info}>
              <p className={`${styles.name} ${i.removed ? styles.removed : ''}`}>{i.name}</p>
              <p className={styles.meta}>{[i.quantity ? `Qty ${i.quantity}` : null, i.removed ? 'Removed' : null].filter(Boolean).join(' · ')}</p>
            </div>
            {i.finalPrice !== null && <span className={`${styles.lineTotal} ${i.removed ? styles.removed : ''}`}>{formatInr(i.finalPrice)}</span>}
          </div>
        ))}
        <div className={styles.bill}>
          {d.bill.lineItems.map((li, idx) => (
            <div className={styles.billRow} key={`${li.name}-${idx}`}><span>{li.name}</span><span>{li.amount}</span></div>
          ))}
          <div className={styles.billTotal}><span>Total</span><span>{d.bill.grandTotal ?? formatInr(d.totalBill)}</span></div>
        </div>
        {d.hasRefunds && <p className={styles.notice}>Some of this order was refunded. Check the Swiggy app for refund status.</p>}
      </div>
    );
  }
  // Tool not available for this account: show what the order list already told us.
  return (
    <div>
      <p className={styles.sectionLabel}>Items</p>
      {order?.items.map((i, idx) => (
        <div className={styles.cartItem} key={`${i.name}-${idx}`}>
          <div className={styles.info}><p className={styles.name}>{i.name}</p>{i.quantity && <p className={styles.meta}>Qty {i.quantity}</p>}</div>
        </div>
      ))}
      {order?.totalAmount !== null && order?.totalAmount !== undefined && (
        <div className={styles.billTotal}><span>Total</span><span>{formatInr(order.totalAmount)}</span></div>
      )}
      <p className={styles.hint}>{d && !d.available ? d.message : 'Itemized details are loading…'}</p>
    </div>
  );
}

function Panel({ initialOrderId, onClose }: { initialOrderId: string | null; onClose: () => void }) {
  const [viewId, setViewId] = useState<string | null>(initialOrderId);
  const list = useOrderList(true, initialOrderId);
  const order = viewId ? list.orders?.find(o => o.orderId === viewId) ?? null : null;

  return (
    <>
      {/* The title/back-button toggle with viewId (internal navigation state), so it's rendered as plain content
          reusing Sheet's own header classes, rather than via Sheet's title/subtitle props (which are for a header
          that's fixed for the sheet's whole open lifetime, e.g. FoodOrderSheet's). */}
      <div className={sheetStyles.header}>
        {viewId && (
          <button type="button" className={styles.backBtn} onClick={() => setViewId(null)}><ChevronLeft aria-hidden /> All orders</button>
        )}
        <h2 className={sheetStyles.title}>{viewId ? (order && itemsLine(order)) || `Order ${viewId}` : 'Your Instamart orders'}</h2>
        <p className={sheetStyles.subtitle}>{viewId ? 'Live status and details' : 'Track an order or look back at past ones'}</p>
      </div>

      {list.error && !list.orders ? (
        <div className={styles.centered}>
          <p className={styles.outcomeBody}>{list.error}</p>
          <Button onClick={list.reload}>Try again</Button>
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
            label="Report a problem with this order"
            input={{
              tool: order && isPastOrder(order.status) ? 'get_order_details' : 'get_delivery_status',
              errorMessage: orderProblemMessage(viewId),
              flow: 'Viewing the order in the app',
              context: { orderId: viewId, ...(order?.addressId ? { addressId: order.addressId } : {}) },
            }}
          />
        </>
      ) : list.loading ? (
        <OrderListSkeleton />
      ) : (
        <OrderList orders={list.orders ?? []} onPick={setViewId} />
      )}

      <Button variant="quiet" className={styles.actionGap} onClick={onClose}>Close</Button>
    </>
  );
}

// Order history + live tracking + itemized details, reachable from the header at any time and from the
// order-placed screen. Phase 3 (2026-09): now components/ui/Sheet — follows the light/dark toggle like the rest of
// the app instead of the old hardcoded-dark styling, and picks up Sheet's swipe-to-close and Escape-to-close for
// free (this sheet never had either before; a straightforward improvement, not a behavior change to preserve).
export function InstamartOrdersSheet() {
  const ui = useOrdersUi();
  const isOpen = ui.open && ui.kind === 'instamart';
  return (
    <Sheet open={isOpen} onClose={closeOrders} ariaLabel="Your Instamart orders" drag>
      {/* keyed by session: every open starts from a fresh list/order view */}
      <Panel key={ui.session} initialOrderId={ui.orderId} onClose={closeOrders} />
    </Sheet>
  );
}
