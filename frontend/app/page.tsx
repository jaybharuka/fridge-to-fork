'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useScanStream } from '@/hooks/useScanStream';
import { usePhotoUpload } from '@/hooks/usePhotoUpload';
import { useYoutubeVideos } from '@/hooks/useYoutubeVideos';
import { useToast } from '@/hooks/useToast';
import { useAuth } from '@/hooks/useAuth';
import { usePrefetchProducts } from '@/hooks/useInstamartProducts';
import { useSelectedAddressId } from '@/lib/addressStore';
import { getItemsToOrder } from '@/hooks/useRecipeChecklist';
import { consumePendingOrder, savePendingOrder } from '@/lib/pendingOrder';
import { clearResultsSnapshot, consumeResultsSnapshot, saveResultsSnapshot, type ResultsSnapshot } from '@/lib/resultsPersistence';
import { ConnectGate } from '@/components/auth/ConnectGate';
import { FoodOrdersSheet } from '@/components/results/FoodOrdersSheet';
import { InstamartOrdersSheet } from '@/components/results/InstamartOrdersSheet';
import { Landing } from '@/components/landing/Landing';
import { LoadingOverlay } from '@/components/loading/LoadingOverlay';
import { PhotoScanScreen } from '@/components/loading/PhotoScanScreen';
import { AppHeader } from '@/components/results/AppHeader';
import { Results } from '@/components/results/Results';
import { Toast } from '@/components/results/Toast';
import { showsPhotoScan } from '@/lib/scanView';
import { landingAction } from '@/lib/landingAction';
import { clearProductCaches } from '@/lib/instamartSearch';
import { checklistFrom, stepsFrom, type SavedRecipe } from '@/lib/savedRecipes';

const DEFAULT_SERVINGS = 2;

// Replaces startScan()/resetToLanding()/handleEvent()'s DOM orchestration
// (templates/index.html:4033-4041, 4543-4549, 4614-4624) with phase-driven
// rendering: useScanStream owns the phase, this owns what each phase shows.
export default function Home() {
  // Resumes state stashed right before a "Connect with Swiggy" click sent the
  // user through the full-page OAuth redirect (/auth/login -> Swiggy ->
  // /auth/callback -> back here) — see lib/pendingOrder.ts. Read once,
  // synchronously, before anything else can: consumePendingOrder() is
  // one-shot, so it must not be called a second time on the same mount.
  const [restoredOrder] = useState(() => consumePendingOrder());
  // Resumes results lost to an ordinary in-app navigation (the About/FAQ/
  // Contact footer links, or a hard reload/tab close) — see
  // lib/resultsPersistence.ts. restoredOrder, when present, is the more
  // specific/recent stash (written for an explicit action a moment ago), so
  // it always wins; the results snapshot is only consumed when there's
  // nothing more specific to restore instead.
  const [restoredResults] = useState<ResultsSnapshot | null>(() => (restoredOrder ? null : consumeResultsSnapshot()));

  const [targetDish, setTargetDish] = useState(() => restoredResults?.targetDish ?? '');
  const [servings, setServings] = useState(() => restoredOrder?.servings ?? restoredResults?.servings ?? DEFAULT_SERVINGS);
  const [tab, setTab] = useState<'order' | 'recipe'>(() => restoredResults?.tab ?? 'order');
  // Gates the handoff from PhotoScanScreen to Results. Deliberately NOT
  // derived from `phase`: the photo-scan screen goes up the instant Get
  // Recipe is tapped and stays up through its own reveal animation, which
  // outlives step1 and can outlive `complete`.
  const [photoDetectionRevealed, setPhotoDetectionRevealed] = useState(false);
  const [orderSheetOpen, setOrderSheetOpen] = useState(false);
  const [focusIngredient, setFocusIngredient] = useState<string | null>(null);
  // Recreated per scan — resetResultTabs() (templates/index.html:3565).
  const [recipeDotDismissed, setRecipeDotDismissed] = useState(false);

  const { state, startScan, toggleChecklistItem, reset, restore, selectMeal, replanCustomDish } = useScanStream();
  const { fetchVideos } = useYoutubeVideos();
  const toast = useToast();
  const photos = usePhotoUpload(toast.show);
  const auth = useAuth();
  const connected = auth.status === 'connected';

  const dishName = state.recommendedMeal ?? '';
  const heroPhotoUrl = photos.thumbnailUrls[0] ?? '';

  // One shared cache for DishHeroSection and YoutubeCarousel. Memoized —
  // DishHeroSection's effect keys on this callback's identity.
  const fetchYoutubeFirstThumbnail = useCallback(
    () => fetchVideos(dishName).then(d => d.first_thumbnail),
    [fetchVideos, dishName]
  );

  const handleGetRecipe = useCallback(() => {
    // The main button is disabled with neither a dish nor a photo; this keeps any other caller from starting an empty scan.
    // The dish is trimmed so a whitespace-only box counts as empty (as the button's label already assumes).
    const dish = targetDish.trim();
    if (!landingAction(dish, photos.photos.length).enabled) return;
    // The button can be far down the landing page; results opened at that offset hide the progress heading.
    window.scrollTo({ top: 0, behavior: 'instant' });
    setTab('order');
    setPhotoDetectionRevealed(false);
    setRecipeDotDismissed(false);
    if (photos.photos.length > 0) {
      startScan('photo', { files: photos.photos, targetDish: dish, servings });
    } else {
      startScan('recipe', { targetDish: dish, servings });
    }
  }, [photos.photos, targetDish, servings, startScan]);

  const handleResetToLanding = useCallback(() => {
    reset();
    clearResultsSnapshot(); // otherwise a later leave-and-return would resurrect the results just reset away
    photos.clear();
    setTab('order');
    setPhotoDetectionRevealed(false);
    setOrderSheetOpen(false);
    setRecipeDotDismissed(false);
  }, [reset, photos]);

  // The back chevron means "start over": on top of the reset above, the typed dish and the servings go back to their
  // defaults too, so the landing page is genuinely fresh. Not folded into handleResetToLanding itself: the error card's
  // "Try again" and the logo reuse that one, and a retry should keep what the user typed.
  const handleBackToLanding = useCallback(() => {
    handleResetToLanding();
    setTargetDish('');
    setServings(DEFAULT_SERVINGS);
  }, [handleResetToLanding]);

  // "Cook again": the saved checklist opens as results, with a fresh Instamart search and no earlier prices.
  const handleOpenSaved = useCallback((recipe: SavedRecipe) => {
    clearProductCaches();
    photos.clear();
    setServings(recipe.servings || DEFAULT_SERVINGS);
    setTab('order');
    setPhotoDetectionRevealed(false);
    setRecipeDotDismissed(false);
    restore({ recommendedMeal: recipe.title, reasoning: '', checklist: checklistFrom(recipe), topUpSuggestions: [], cookingSteps: stepsFrom(recipe) });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, [photos, restore]);

  const handleTabChange = useCallback((next: 'order' | 'recipe') => {
    if (next === 'recipe') setRecipeDotDismissed(true);
    setTab(next);
  }, []);

  // Meal Suggestions card click / free-text custom dish — both reuse the
  // fridge contents this scan already detected, never re-scanning the photo.
  // See useScanStream.selectMeal/replanCustomDish.
  const handleSelectMeal = useCallback(
    (suggestion: (typeof state.suggestions)[number]) => {
      selectMeal(suggestion, state.detectedIngredients, servings);
    },
    [selectMeal, state.detectedIngredients, servings]
  );
  const handleCustomDish = useCallback(
    (dishName: string) => {
      replanCustomDish(dishName, state.detectedIngredients, servings);
    },
    [replanCustomDish, state.detectedIngredients, servings]
  );

  // Groceries go through the staged Instamart sheet (real products -> real
  // cart -> explicit Place order); it also works with nothing missing, offering
  // just the add-on suggestions.
  const handleOrderGroceries = useCallback(() => {
    setFocusIngredient(null);
    setOrderSheetOpen(true);
  }, []);

  // A checklist row's Instamart match opens the same sheet, scrolled to that item.
  const handleOpenProduct = useCallback((ingredientName: string) => {
    setFocusIngredient(ingredientName);
    setOrderSheetOpen(true);
  }, []);

  // Start searching Instamart the moment the missing list is known, not when the sheet opens.
  const missingNames = useMemo(() => getItemsToOrder(state.checklist).map(i => i.name), [state.checklist]);
  usePrefetchProducts(missingNames, connected, useSelectedAddressId());

  // Stashes just enough state to resume the in-progress order after the
  // full-page OAuth redirect a "Connect with Swiggy" click triggers — see
  // lib/pendingOrder.ts. Two call sites: the order sheet's inline CTA
  // (reopens the sheet with top-up picks intact) and ScanStatusCard's CTA
  // (no top-ups, sheet not reopened).
  const handleSheetConnectClick = useCallback((selectedTopUpNames: string[]) => {
    savePendingOrder({
      recommendedMeal: state.recommendedMeal ?? '',
      reasoning: state.reasoning,
      checklist: state.checklist,
      topUpSuggestions: state.topUpSuggestions,
      selectedTopUpNames,
      reopenOrderSheet: true,
      servings,
      cookingSteps: state.cookingSteps,
    });
  }, [state.recommendedMeal, state.reasoning, state.checklist, state.topUpSuggestions, state.cookingSteps, servings]);

  const handleResultCardConnectClick = useCallback(() => {
    savePendingOrder({
      recommendedMeal: state.recommendedMeal ?? '',
      reasoning: state.reasoning,
      checklist: state.checklist,
      topUpSuggestions: state.topUpSuggestions,
      selectedTopUpNames: [],
      reopenOrderSheet: false,
      servings,
      cookingSteps: state.cookingSteps,
    });
  }, [state.recommendedMeal, state.reasoning, state.checklist, state.topUpSuggestions, state.cookingSteps, servings]);

  useEffect(() => {
    if (!restoredOrder) return;
    restore({
      recommendedMeal: restoredOrder.recommendedMeal,
      reasoning: restoredOrder.reasoning,
      checklist: restoredOrder.checklist,
      topUpSuggestions: restoredOrder.topUpSuggestions,
      cookingSteps: restoredOrder.cookingSteps,
    });
    setTab('order');
    if (restoredOrder.reopenOrderSheet) setOrderSheetOpen(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Same restore as above, for an ordinary in-app navigation away and back
  // rather than the OAuth round trip — see lib/resultsPersistence.ts.
  // targetDish/servings/tab already got their restored values from
  // restoredResults at initial state (above); this only needs to rehydrate
  // useScanStream's own reducer state, same as the OAuth path does.
  useEffect(() => {
    if (!restoredResults) return;
    restore({
      recommendedMeal: restoredResults.recommendedMeal,
      reasoning: restoredResults.reasoning,
      checklist: restoredResults.checklist,
      topUpSuggestions: restoredResults.topUpSuggestions,
      cookingSteps: restoredResults.cookingSteps,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keeps a snapshot of "what's worth restoring right now" current after
  // every render (a deps-less effect, not a during-render assignment — refs
  // aren't meant to be written while rendering), without re-subscribing the
  // listeners below on every state change. null whenever there's nothing
  // worth saving (no results reached yet, or the user has reset to landing).
  const snapshotToSaveRef = useRef<ResultsSnapshot | null>(null);
  useEffect(() => {
    snapshotToSaveRef.current =
      state.phase === 'results' && state.recommendedMeal // a failed plan leaves nothing worth restoring
        ? { recommendedMeal: state.recommendedMeal ?? '', reasoning: state.reasoning, checklist: state.checklist, topUpSuggestions: state.topUpSuggestions, targetDish, servings, tab, cookingSteps: state.cookingSteps }
        : null;
  });

  // Saves right before the results are actually about to be lost. A
  // client-side route change (the footer's About/FAQ/Contact links) never
  // unloads the document, so pagehide/visibilitychange never fire for it —
  // only React unmounting Home does, which the effect cleanup below catches.
  // pagehide/visibilitychange remain necessary for the other case, an actual
  // browser-level navigation away (hard reload, closing the tab) — where
  // React's own unmount cleanup isn't guaranteed to run before the page is
  // torn down.
  useEffect(() => {
    const save = () => {
      if (snapshotToSaveRef.current) saveResultsSnapshot(snapshotToSaveRef.current);
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') save();
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('pagehide', save);
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('pagehide', save);
      save();
    };
  }, []);

  // The gate can appear mid-session (a 5-day Swiggy token expiring): keep the recipe if there is one.
  const handleGateConnectClick = useCallback(() => {
    if (state.checklist.length > 0) handleResultCardConnectClick();
  }, [state.checklist.length, handleResultCardConnectClick]);

  const showLanding = state.phase === 'idle';
  // Ruling B: once the scan screen is up it stays up until its OWN
  // onRevealComplete fires — `complete`/`error` can (and for a fast backend
  // routinely does) move `phase` off 'photo-scanning' mid-reveal, and that
  // must not yank the screen and strand the reveal timers. Hence keyed on
  // the reveal flag, not `phase`. The one `phase`-ish term left is
  // step1Received (not `detectedIngredients.length` — a scan that finds
  // zero ingredients also leaves that array empty, and must still get its
  // reveal/settle beat rather than being treated as "step1 never fired"):
  // an error before step1 means no reveal will ever run, so the screen must
  // give way to the error card.
  const showPhotoScan = showsPhotoScan(state.hasPhoto, photoDetectionRevealed, state.phase, state.step1Received);
  // "Has the user actually seen results yet" — drives ScanStatusCard's
  // inline-strip vs. full-page error variant. `phase === 'results'` alone
  // misses an error that lands after the reveal finished but before
  // 'complete' (phase is 'error' by then, but results ARE on screen).
  const resultsAlreadyShown = state.phase === 'results' || (state.hasPhoto && photoDetectionRevealed);
  // Mounted for the whole photo-scanning phase (behind the fixed overlay) so
  // FridgeSummaryHeader's thumbnail already occupies its final position when
  // the crossfade starts — see its comment on the FLIP-clone replacement.
  const showResults =
    state.phase === 'results' || state.phase === 'error' || state.phase === 'photo-scanning';

  return (
    <div>
      <AppHeader onLogoClick={handleResetToLanding} onBack={showLanding ? undefined : handleBackToLanding} />

      <main id="main-content">
      {!connected ? (
        <ConnectGate checking={auth.status === 'loading'} onConnectClick={handleGateConnectClick} />
      ) : (
      <>
      {showLanding && (
        <Landing
          targetDish={targetDish}
          onTargetDishChange={setTargetDish}
          servings={servings}
          onServingsChange={setServings}
          photos={photos}
          onGetRecipe={handleGetRecipe}
          submitState="ready"
          onOpenSaved={handleOpenSaved}
        />
      )}

      <LoadingOverlay
        visible={state.phase === 'loading'}
        hasPhoto={state.hasPhoto}
        headlineText={targetDish ? `Looking up ${targetDish}` : 'Finding your recipe'}
        onBack={handleBackToLanding}
      />

      <PhotoScanScreen
        visible={showPhotoScan}
        photoUrls={photos.thumbnailUrls}
        detectedIngredients={state.step1Received ? state.detectedIngredients : null}
        firstLook={state.firstLook}
        earlySuperseded={state.earlySuperseded}
        onRevealComplete={() => setPhotoDetectionRevealed(true)}
        onRetry={handleGetRecipe}
        onBack={handleBackToLanding}
      />

      {showResults && (
        <Results
          state={state}
          servings={servings}
          tab={tab}
          onTabChange={handleTabChange}
          onLockedTabClick={() => toast.show('Still loading your recipe...')}
          recipeHasUnreadDot={!recipeDotDismissed}
          heroPhotoUrl={heroPhotoUrl}
          fridgeVisible={!showPhotoScan}
          resultsAlreadyShown={resultsAlreadyShown}
          fetchVideos={fetchVideos}
          fetchYoutubeFirstThumbnail={fetchYoutubeFirstThumbnail}
          onToggleChecklistItem={toggleChecklistItem}
          onSelectMeal={handleSelectMeal}
          onCustomDish={handleCustomDish}
          onOrderGroceries={handleOrderGroceries}
          onOpenProduct={handleOpenProduct}
          focusIngredient={focusIngredient}
          orderSheetOpen={orderSheetOpen}
          onCloseOrderSheet={() => setOrderSheetOpen(false)}
          onSheetConnectClick={handleSheetConnectClick}
          initialSelectedTopUpNames={restoredOrder?.reopenOrderSheet ? restoredOrder.selectedTopUpNames : undefined}
          onResultCardConnectClick={handleResultCardConnectClick}
          onResetToLanding={handleResetToLanding}
        />
      )}
      </>
      )}
      </main>

      {connected && <InstamartOrdersSheet />}
      {connected && <FoodOrdersSheet />}
      <Toast message={toast.message} />
    </div>
  );
}
