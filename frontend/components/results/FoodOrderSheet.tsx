'use client';

import { Link2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useFoodOrder, type Stage } from '@/hooks/useFoodOrder';
import { useAuth } from '@/hooks/useAuth';
import { useSelectedAddressId } from '@/lib/addressStore';
import { pickProblem } from '@/lib/foodSelection';
import { openOrders } from '@/lib/ordersUi';
import { sheetLocked } from '@/lib/uiLogic';
import { Button } from '@/components/ui/Button';
import { formatInr } from '@/lib/food';
import type { ReportContext } from '@/lib/instamart';
import { Sheet } from '@/components/ui/Sheet';
import { AddressPicker } from './AddressPicker';
import { FoodOutcome } from './FoodOutcome';
import { FoodPicker } from './FoodPicker';
import { FoodReview } from './FoodReview';
import { OrderFooter } from './OrderFooter';
import { ReportProblem } from './ReportProblem';
import resultsStyles from './results.module.css';
import styles from './instamart.module.css';

interface FoodOrderSheetProps {
  open: boolean;
  /** The recipe's dish, used as the search query. */
  dish: string;
  onClose: () => void;
  /** Fired once a real Swiggy photo turns up for this dish (the first search result that has one) — lets the hero
   *  upgrade from its stock photo. Best-effort: never blocks or changes anything else in this sheet. */
  onDishImageFound?: (url: string) => void;
}

const SUBTITLES: Record<Stage, string> = {
  searching: 'Finding it on Swiggy…',
  picking: 'Choose a dish to add to your cart',
  building: 'Building your cart…',
  reviewing: 'Review your order before placing it',
  placing: 'Placing your order…',
  done: 'Order status',
  error: 'Something went wrong',
};

// Nothing is added to a cart or ordered until the user has seen real dishes from real restaurants (picker), then
// the real cart Swiggy will bill (review), and taps a separate "Place order". Always dark, like the Instamart sheet.
export function FoodOrderSheet({ open, dish, onClose, onDishImageFound }: FoodOrderSheetProps) {
  const auth = useAuth();
  const order = useFoodOrder();
  const { state } = order;
  const connected = auth.status === 'connected';

  // Reports the first result that actually has a photo — once per dish, so reopening the sheet or a later
  // rebuild doesn't keep re-reporting the same (or a different) url once the hero has already upgraded.
  const reportedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!onDishImageFound || reportedFor.current === dish) return;
    const found = state.results.find(r => r.imageUrl)?.imageUrl;
    if (found) {
      reportedFor.current = dish;
      onDishImageFound(found);
    }
  }, [state.results, dish, onDishImageFound]);

  const [addressOpen, setAddressOpen] = useState(false);
  const selectedAddressId = useSelectedAddressId();

  // Start the search each time the sheet opens (or once the account is connected).
  useEffect(() => {
    if (!open || !connected) return;
    void order.search(dish, selectedAddressId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, connected]);

  const placing = state.stage === 'placing';
  const close = () => { if (!placing) onClose(); }; // a request is in flight: the user must see its outcome

  const openResult = state.results.find(r => r.menuItemId === state.openId) ?? null;
  const problem = openResult && state.picks ? pickProblem(openResult, state.picks) : null;
  const selectedPayment = state.review?.payment.options.find(o => o.key === state.paymentKey) ?? null;
  // Identifiers a problem report should carry (no names, phone numbers or address text).
  const restaurantId = state.review?.restaurant.id ?? openResult?.restaurant.id ?? null;
  const addressId = state.review?.address.id ?? state.address?.id ?? null;
  const reportContext: ReportContext = {
    ...(addressId ? { addressId } : {}),
    ...(restaurantId ? { restaurantId } : {}),
    ...(openResult ? { menu_item_id: openResult.menuItemId } : {}),
    ...(selectedPayment ? { paymentMethod: selectedPayment.type === 'cod' ? 'Cash' : 'UPI' } : {}),
    ...(state.appliedCoupon ? { couponCode: state.appliedCoupon.code } : {}),
  };
  const noticeReport = state.notice && state.noticeTool && (
    <ReportProblem
      product="food"
      input={{ tool: state.noticeTool, errorMessage: state.notice, flow: state.review ? 'Reviewed the Food cart' : 'Chose a dish and built the Food cart', context: reportContext }}
    />
  );
  const needsConnect = auth.status === 'disconnected' || state.authNeeded;
  const busy = auth.status === 'loading' || state.stage === 'searching' || state.stage === 'building';
  const locked = sheetLocked(state.stage, state.outcome?.status ?? null);

  // Pinned under the scrolling list so the next step is never scrolled away.
  const pickFooter = !needsConnect && !busy && state.stage === 'picking' && !addressOpen && !!openResult && !!state.picks && !!state.address && (
    <OrderFooter label={`${state.picks.quantity} × ${openResult.name}`} value="">
      <Button disabled={problem !== null} onClick={() => order.buildCart(state.address!.id, openResult, state.picks!)}>
        {problem ? 'Finish your choices to continue' : 'Review cart'}
      </Button>
    </OrderFooter>
  );
  const reviewFooter = !needsConnect && !!state.review && (state.stage === 'reviewing' || placing) && (
    <OrderFooter strong label="To pay" value={state.review.total !== null ? formatInr(state.review.total) : ''} note={placing ? 'Please keep this open until it finishes.' : null}>
      <Button
        loading={placing}
        disabled={state.couponBusy !== null || !selectedPayment || !state.review.canCheckout || state.review.total === null || !state.idempotencyKey}
        onClick={() => order.placeOrder(state.review!.address.id, state.review!.total!, state.idempotencyKey!, selectedPayment!.key)}
      >
        {placing ? 'Placing your order…' : selectedPayment?.type === 'cod' ? 'Place order · Pay on delivery' : 'Continue to payment'}
      </Button>
    </OrderFooter>
  );

  return (
    <Sheet
      open={open}
      onClose={close}
      onClosed={() => order.reset()}
      ariaLabel={`Order ${dish} from Swiggy`}
      title={`Order ${dish} from Swiggy`}
      subtitle={needsConnect ? 'Connect Swiggy to continue' : SUBTITLES[state.stage]}
      footer={pickFooter || reviewFooter || undefined}
      closeButton
      drag
      dismissable={!locked}
    >
        <p className={resultsStyles.orderSheetSwiggy}>Powered by <strong>Swiggy</strong></p>

        {/* Phase 4 (2026-09): keying this pane on stage/addressOpen/needsConnect gives every stage swap (searching ->
            picking -> building -> reviewing -> placing -> done, plus the address-picker sub-view) a real mount, so
            the CSS entrance animation (styles.stagePane) actually replays instead of the content just snapping. */}
        <div key={`${state.stage}-${addressOpen}-${needsConnect}`} className={styles.stagePane}>
        {needsConnect ? (
          <div className={resultsStyles.orderSheetAuthNotice}>
            <p>Connect your Swiggy account to see real restaurants, dishes and prices near you.</p>
            <a className={resultsStyles.orderSheetAuthCta} href="/auth/login?next=/"><Link2 /> Connect with Swiggy</a>
          </div>
        ) : busy ? (
          <div className={styles.list} aria-busy="true" aria-label={SUBTITLES[state.stage]}>
            {[0, 1, 2].map(i => <div key={i} className={styles.skeleton} />)}
          </div>
        ) : state.stage === 'error' ? (
          <div className={styles.centered}>
            <p className={styles.outcomeBody}>{state.error}</p>
            <Button onClick={() => order.search(dish, selectedAddressId)}>Try again</Button>
            <Button variant="quiet" onClick={close}>Close</Button>
            <ReportProblem
              product="food"
              input={{ tool: state.errorTool ?? 'search_menu', errorMessage: state.error ?? 'Search failed', flow: 'Searched Swiggy Food for the dish', context: { ...((state.address?.id ?? selectedAddressId) ? { addressId: (state.address?.id ?? selectedAddressId) as string } : {}), query: dish } }}
            />
          </div>
        ) : state.stage === 'done' && state.outcome ? (
          <FoodOutcome outcome={state.outcome} payOnDelivery={selectedPayment?.type === 'cod'} onClose={onClose} onBackToCart={order.backToPicking} onTrack={id => { onClose(); openOrders(id, 'food', state.review?.address.id ?? null); }} onCheckOrders={() => { onClose(); openOrders(null, 'food', state.review?.address.id ?? null); }} reportTool={selectedPayment && selectedPayment.type !== 'cod' ? 'check_payment_status' : 'place_food_order'} reportContext={reportContext} />
        ) : state.stage === 'picking' && addressOpen ? (
          <AddressPicker
            currentId={state.address?.id ?? null}
            onBack={() => setAddressOpen(false)}
            onChoose={id => {
              setAddressOpen(false);
              // Availability, prices and delivery time depend on the address, so a different one restarts the search.
              if (id !== state.address?.id) void order.search(dish, id);
            }}
          />
        ) : state.stage === 'picking' ? (
          <>
            {state.notice && <p className={styles.notice}>{state.notice}</p>}
            {noticeReport}
            {state.address && (
              <div className={styles.addressRow}>
                <p className={styles.address}>Delivering to <strong>{state.address.label}</strong>, {state.address.addressLine}</p>
                <button type="button" className={styles.tapBtn} onClick={() => setAddressOpen(true)}>Change</button>
              </div>
            )}
            <FoodPicker
              results={state.results}
              openId={state.openId}
              picks={state.picks}
              onOpen={order.open}
              onLoadOptions={r => { if (state.address) void order.loadOptions(state.address.id, r); }}
              loadingOptionsId={state.loadingOptionsId}
              onClose={order.closeItem}
              onVariant={order.chooseVariant}
              onAddon={order.chooseAddon}
              onQuantity={order.setQty}
            />
            <p className={styles.hint}>Nothing is ordered yet. You&apos;ll review the real cart next.</p>
          </>
        ) : state.review ? (
          <>
            {state.notice && <p className={styles.notice}>{state.notice}</p>}
            {noticeReport}
            <FoodReview
              review={state.review}
              coupons={state.coupons}
              appliedCoupon={state.appliedCoupon}
              couponBusy={state.couponBusy}
              paymentKey={state.paymentKey}
              disabled={placing}
              onSelectPayment={order.selectPayment}
              onApplyCoupon={code => order.applyCoupon(state.review!.address.id, code, state.review!.restaurant)}
            />
            <Button variant="ghost" disabled={placing} onClick={order.backToPicking}>Edit dish</Button>
          </>
        ) : null}
        </div>
    </Sheet>
  );
}
