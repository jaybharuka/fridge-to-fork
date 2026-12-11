'use client';

import { Link2 } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ChecklistItem, TopUpSuggestion } from '@/lib/types';
import { selectionsFrom, useInstamartOrder, type Stage } from '@/hooks/useInstamartOrder';
import { useAuth } from '@/hooks/useAuth';
import { useGoToItems } from '@/hooks/useInstamartAddresses';
import { useSelectedAddressId } from '@/lib/addressStore';
import { formatInr } from '@/lib/instamart';
import { cheaperOptions, type Swap } from '@/lib/budget';
import { openOrders } from '@/lib/ordersUi';
import { sheetLocked } from '@/lib/uiLogic';
import { Button } from '@/components/ui/Button';
import { Sheet } from '@/components/ui/Sheet';
import { AddressPicker } from './AddressPicker';
import { BudgetSection, BudgetStatusLine } from './BudgetSection';
import { OrderFooter } from './OrderFooter';
import { ReportProblem } from './ReportProblem';
import { InstamartOutcome } from './InstamartOutcome';
import { estimateSubtotal, InstamartPicker } from './InstamartPicker';
import { InstamartReview } from './InstamartReview';
import { InstamartSearchBox } from './InstamartSearchBox';
import { TopUpCard } from './TopUpCard';
import { UnsplashCredits } from '@/components/shared/UnsplashCredit';
import type { UnsplashCredit } from '@/lib/unsplash';
import { UsualItems } from './UsualItems';
import resultsStyles from './results.module.css';
import styles from './instamart.module.css';

interface InstamartOrderSheetProps {
  open: boolean;
  itemsToOrder: ChecklistItem[];
  topUpSuggestions: TopUpSuggestion[];
  /** Add-ons to re-select when reopening after the OAuth round trip (lib/pendingOrder.ts). */
  initialSelectedTopUpNames?: string[];
  /** Checklist item the user tapped: its row is scrolled into view and highlighted once products load. */
  focusIngredient?: string | null;
  onClose: () => void;
  /** Fired just before "Connect with Swiggy" navigates away, so the caller can stash state to resume. */
  onConnectClick: (selectedTopUpNames: string[]) => void;
}

const SUBTITLES: Record<Stage, string> = {
  searching: 'Searching Instamart…',
  picking: 'Choose what to add to your cart',
  building: 'Building your cart…',
  reviewing: 'Review your cart before ordering',
  placing: 'Placing your order…',
  done: 'Order status',
  error: 'Something went wrong',
};

// Replaces the old single "Confirm order" sheet. Nothing is added to a cart or
// ordered until the user has seen real Instamart products (picker), then the
// real cart Swiggy will bill (review), and taps a separate "Place order".
// Always dark regardless of site theme — same reasoning as the dish hero.
export function InstamartOrderSheet({ open, itemsToOrder, topUpSuggestions, initialSelectedTopUpNames, focusIngredient, onClose, onConnectClick }: InstamartOrderSheetProps) {
  const auth = useAuth();
  const order = useInstamartOrder();
  const { state } = order;
  const connected = auth.status === 'connected';

  const [addressOpen, setAddressOpen] = useState(false);
  const [topUpCredits, setTopUpCredits] = useState<Record<string, UnsplashCredit>>({});
  const addTopUpCredit = useCallback((name: string, credit: UnsplashCredit) => setTopUpCredits(prev => (prev[name] === credit ? prev : { ...prev, [name]: credit })), []);
  const selectedAddressId = useSelectedAddressId();
  const panelRef = useRef<HTMLDivElement>(null);
  // Held here, not in the review: switching an item rebuilds the cart, which remounts the review.
  const [budget, setBudget] = useState('');

  // Start (or restart after connecting) the search each time the sheet opens.
  useEffect(() => {
    if (!open || !connected) return;
    const missing = itemsToOrder.map(i => i.name);
    const restored = (initialSelectedTopUpNames ?? []).filter(n => !missing.includes(n));
    void order.search([...missing, ...restored], restored, selectedAddressId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, connected]);

  useEffect(() => {
    if (state.stage !== 'picking' || !focusIngredient) return;
    const rows = panelRef.current?.querySelectorAll<HTMLElement>('[data-ingredient]') ?? [];
    Array.from(rows).find(el => el.dataset.ingredient === focusIngredient)?.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }, [state.stage, focusIngredient]);

  // Your usual items at this address; the recipe-based suggestions are only the fallback when there are none.
  const usual = useGoToItems(state.address?.id ?? null, open && state.stage === 'picking');

  const placing = state.stage === 'placing';
  const usualFresh = usual.items.filter(r => !state.results.some(x => x.ingredient === r.ingredient));
  const showTopUps = !usual.loading && usual.items.length === 0 && topUpSuggestions.length > 0;
  const selectedPayment = state.review?.payment.options.find(o => o.key === state.paymentKey) ?? null;
  // Identifiers a problem report should carry (no names or phone numbers).
  const reportContext = {
    ...(state.review?.address.id ? { addressId: state.review.address.id } : {}),
    ...(selectedPayment ? { paymentMethod: selectedPayment.type === 'cod' ? 'Cash' : 'UPI' } : {}),
    ...(state.appliedCoupon ? { couponCode: state.appliedCoupon.code } : {}),
  };
  const close = () => { if (!placing) onClose(); }; // a request is in flight: the user must see its outcome

  const selectedTopUps = new Set(state.extras);
  // For the search box: which variations are already in the order, and which item names are taken.
  const chosenSpinIds = new Set(Object.values(state.choices).map(c => c.spinId).filter((id): id is string => !!id));
  const takenLabels = new Set(state.results.map(r => r.ingredient));
  const toggleTopUp = (name: string) => {
    if (selectedTopUps.has(name)) order.removeExtra(name);
    else void order.addExtra(name);
  };

  // The user tapped "Switch": same pick and cart build as doing it by hand in the picker, then a fresh review to confirm.
  const switchTo = (swap: Swap) => {
    const choices = { ...state.choices, [swap.ingredient]: { spinId: swap.to.spinId, quantity: swap.quantity } };
    order.pick(swap.ingredient, swap.to.spinId);
    order.setQuantity(swap.ingredient, swap.quantity);
    void order.buildCart(state.review!.address.id!, selectionsFrom({ ...state, choices }));
  };

  const { count, amount } = estimateSubtotal(state.results, state.choices);
  const addOnsSearching = state.extras.some(n => !state.results.some(r => r.ingredient === n));
  const needsConnect = auth.status === 'disconnected' || state.authNeeded;
  const locked = sheetLocked(state.stage, state.outcome?.status ?? null);
  const loadingStage = auth.status === 'loading' || state.stage === 'searching' || state.stage === 'building';

  // What stays pinned under the scrolling list: the running total and the one action, so neither is ever scrolled away.
  const pickFooter = !needsConnect && !loadingStage && state.stage === 'picking' && !addressOpen && (
    <OrderFooter label={`${count} item${count === 1 ? '' : 's'}`} value={count === 0 ? '' : `About ${formatInr(amount)}`}>
      <Button
        disabled={count === 0 || !state.address || addOnsSearching}
        onClick={() => state.address && order.buildCart(state.address.id, selectionsFrom(state))}
      >
        {addOnsSearching ? 'Searching add-ons…' : count === 0 ? 'Pick at least one item' : 'Review cart'}
      </Button>
    </OrderFooter>
  );
  const reviewFooter = !needsConnect && !!state.review && (state.stage === 'reviewing' || placing) && (
    <OrderFooter
      strong
      label="To pay"
      value={state.review.total ?? ''}
      status={budget ? <BudgetStatusLine total={state.review.total} budget={budget} /> : null}
      note={placing ? 'Please keep this open until it finishes.' : null}
    >
      <Button
        loading={placing}
        disabled={state.couponBusy !== null || !selectedPayment || !state.review.canCheckout || !state.review.address.id || !state.review.total || !state.idempotencyKey}
        onClick={() => order.placeOrder(state.review!.address.id!, state.review!.total!, state.idempotencyKey!, selectedPayment!.key)}
      >
        {placing ? 'Placing your order…' : selectedPayment?.type === 'cod' ? 'Place order · Pay on delivery' : 'Continue to payment'}
      </Button>
    </OrderFooter>
  );

  return (
    <Sheet
      ref={panelRef}
      open={open}
      onClose={close}
      onClosed={() => order.reset()}
      ariaLabel="Your Instamart order"
      title="Your Instamart order"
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
            <p>Connect your Swiggy account to see real Instamart products and prices for what you&apos;re missing.</p>
            <a className={resultsStyles.orderSheetAuthCta} href="/auth/login?next=/" onClick={() => onConnectClick(Array.from(selectedTopUps))}>
              <Link2 /> Connect with Swiggy
            </a>
          </div>
        ) : loadingStage ? (
          <div className={styles.list} aria-busy="true" aria-label={SUBTITLES[state.stage]}>
            {[0, 1, 2].map(i => <div key={i} className={styles.skeleton} />)}
          </div>
        ) : state.stage === 'error' ? (
          // role="alert" (ui-ux-pro-max audit phase 4): same gap, same fix as
          // InstamartSearchBox.tsx's own role="alert" error note.
          <div className={styles.centered} role="alert">
            <p className={styles.outcomeBody}>{state.error}</p>
            <Button onClick={() => order.search([...itemsToOrder.map(i => i.name), ...state.extras], state.extras, selectedAddressId)}>Try again</Button>
            <Button variant="quiet" onClick={close}>Close</Button>
            <ReportProblem input={{ tool: 'search_products', errorMessage: state.error ?? 'Search failed', flow: 'Searched Instamart for the missing ingredients', context: state.address?.id ? { addressId: state.address.id } : {} }} />
          </div>
        ) : state.stage === 'done' && state.outcome ? (
          <InstamartOutcome outcome={state.outcome} payOnDelivery={selectedPayment?.type === 'cod'} onClose={onClose} onBackToCart={order.backToPicking} onTrack={id => { onClose(); openOrders(id); }} onCheckOrders={() => { onClose(); openOrders(null); }} reportContext={reportContext} />
        ) : state.stage === 'picking' && addressOpen ? (
          <AddressPicker
            currentId={state.address?.id ?? null}
            onBack={() => setAddressOpen(false)}
            onChoose={id => {
              setAddressOpen(false);
              // Price and stock depend on the address, so a different one restarts the search (and the cart is rebuilt later).
              if (id !== state.address?.id) order.search([...itemsToOrder.map(i => i.name), ...state.extras], state.extras, id);
            }}
          />
        ) : state.stage === 'picking' ? (
          <>
            {state.notice && <p className={styles.notice}>{state.notice}</p>}
            {state.address && state.address.id && (
              <div className={styles.addressRow}>
                <p className={styles.address}>Delivering to <strong>{state.address.label}</strong>, {state.address.addressLine}</p>
                <button type="button" className={styles.tapBtn} onClick={() => setAddressOpen(true)}>Change</button>
              </div>
            )}
            <InstamartPicker
              results={state.results}
              choices={state.choices}
              extras={selectedTopUps}
              focusIngredient={focusIngredient}
              onPick={order.pick}
              onQuantity={order.setQuantity}
              onRemoveExtra={order.removeExtra}
            />
            {state.address?.id && (
              <InstamartSearchBox
                key={state.address.id}
                addressId={state.address.id}
                addedSpinIds={chosenSpinIds}
                takenLabels={takenLabels}
                onAdd={order.addProduct}
              />
            )}
            {usualFresh.length > 0 && <UsualItems items={usualFresh} onAdd={order.addProduct} />}
            {showTopUps && (
              <>
                <p className={styles.sectionLabel}>Add to your order?</p>
                <div className={resultsStyles.orderSheetTopUpCards}>
                  {topUpSuggestions.slice(0, 5).map(item => (
                    <TopUpCard key={item.name} item={item} selected={selectedTopUps.has(item.name)} onToggle={() => toggleTopUp(item.name)} onCredit={addTopUpCredit} />
                  ))}
                </div>
                <UnsplashCredits photos={topUpSuggestions.slice(0, 5).filter(i => topUpCredits[i.name]).map(i => ({ label: i.name, credit: topUpCredits[i.name] }))} />
              </>
            )}
            <p className={styles.hint}>Nothing is ordered yet. You&apos;ll review the real cart next.</p>
          </>
        ) : state.review ? (
          <>
            {state.notice && <p className={styles.notice}>{state.notice}</p>}
            <InstamartReview
              review={state.review}
              adjustments={state.adjustments}
              coupons={state.coupons}
              appliedCoupon={state.appliedCoupon}
              couponBusy={state.couponBusy}
              paymentKey={state.paymentKey}
              disabled={placing}
              onSelectPayment={order.selectPayment}
              onApplyCoupon={code => order.applyCoupon(state.review!.address.id!, code)}
              budget={
                <BudgetSection
                  total={state.review.total}
                  budget={budget}
                  swaps={cheaperOptions(state.review.items, state.results, state.choices)}
                  couponApplied={!!state.appliedCoupon}
                  disabled={placing || state.couponBusy !== null || !state.review.address.id}
                  onBudgetChange={setBudget}
                  onSwitch={switchTo}
                />
              }
            />
            <Button variant="ghost" disabled={placing} onClick={order.backToPicking}>Edit items</Button>
          </>
        ) : null}
        </div>
    </Sheet>
  );
}
