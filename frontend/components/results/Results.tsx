'use client';

import { useCallback, useRef, useState } from 'react';
import type { ScanState } from '@/hooks/useScanStream';
import { getItemsToOrder } from '@/hooks/useRecipeChecklist';
import type { YoutubeData } from '@/hooks/useYoutubeVideos';
import { ActionBar } from './ActionBar';
import { ResultTabBar } from './ResultTabBar';
import { DishHeroSection } from './DishHeroSection';
import { FridgeSummaryHeader } from './FridgeSummaryHeader';
import { FridgeChipsDropdown } from './FridgeChipsDropdown';
import { FridgeLightbox } from './FridgeLightbox';
import { MealSuggestionsSection } from './MealSuggestionsSection';
import { IngredientChecklistCard } from './IngredientChecklistCard';
import { ChoiceCard } from './ChoiceCard';
import { ChecklistSkeleton } from './ResultsSkeleton';
import { PlanningProgress } from '../loading/PlanningProgress';
import { ScanStatusCard } from './ScanStatusCard';
import { showsOnlyErrorCard, showsPlanningProgress } from '@/lib/scanView';
import { FoodOrderSheet } from './FoodOrderSheet';
import { InstamartOrderSheet } from './InstamartOrderSheet';
import { RecipeStepsSection } from './RecipeStepsSection';
import { YoutubeCarousel } from './YoutubeCarousel';
import { SaveRecipeButton } from './SaveRecipeButton';
import styles from './results.module.css';
import actionStyles from './actions.module.css';

type ResultTab = 'order' | 'recipe';

interface ResultsProps {
  state: ScanState;
  servings: number;
  tab: ResultTab;
  onTabChange: (tab: ResultTab) => void;
  onLockedTabClick: () => void;
  recipeHasUnreadDot: boolean;
  /** Object URL of the first uploaded fridge photo — thumbnail + lightbox. */
  heroPhotoUrl: string;
  /** False while PhotoScanScreen is still covering the page; flips to true
   *  on its onRevealComplete, driving the shared-element crossfade. */
  fridgeVisible: boolean;
  /** True once results have actually been shown to the user — an error then
   *  renders as the inline strip rather than the full-page "try again" card. */
  resultsAlreadyShown: boolean;
  fetchVideos: (dishName: string) => Promise<YoutubeData>;
  fetchYoutubeFirstThumbnail: () => Promise<string>;
  onToggleChecklistItem: (index: number) => void;
  onSelectMeal: (suggestion: ScanState['suggestions'][number]) => void;
  onCustomDish: (dishName: string) => void;
  onOrderGroceries: () => void;
  /** Tapping a checklist row's Instamart match: opens the order sheet on that item. */
  onOpenProduct: (ingredientName: string) => void;
  /** Which checklist item the order sheet should scroll to and highlight. */
  focusIngredient?: string | null;
  orderSheetOpen: boolean;
  onCloseOrderSheet: () => void;
  /** Fired just before the sheet's "Connect with Swiggy" CTA navigates —
   *  stashes state to resume after the OAuth round trip (lib/pendingOrder.ts). */
  onSheetConnectClick: (selectedTopUpNames: string[]) => void;
  /** Top-up names to pre-select when the sheet reopens after an OAuth
   *  round trip; undefined for a normal open (starts with nothing selected). */
  initialSelectedTopUpNames?: string[];
  /** Same stash, for the sheet-less "Order the dish from Swiggy" auth card. */
  onResultCardConnectClick: () => void;
  onResetToLanding: () => void;
}

// Assembles #resultsSection — templates/index.html:1940-2069. The sticky
// header group (summary bar + tab bar) sits above the scroll area; the dish
// hero is shared chrome living OUTSIDE both tab panels and shown only
// alongside the Order tab (switchResultTab(), lines 3548-3568).
export function Results({
  state,
  servings,
  tab,
  onTabChange,
  onLockedTabClick,
  recipeHasUnreadDot,
  heroPhotoUrl,
  fridgeVisible,
  resultsAlreadyShown,
  fetchVideos,
  fetchYoutubeFirstThumbnail,
  onToggleChecklistItem,
  onSelectMeal,
  onCustomDish,
  onOrderGroceries,
  onOpenProduct,
  focusIngredient,
  orderSheetOpen,
  onCloseOrderSheet,
  onSheetConnectClick,
  initialSelectedTopUpNames,
  onResultCardConnectClick,
  onResetToLanding,
}: ResultsProps) {
  // Owned here rather than in page.tsx: nothing outside Results reads them.
  // The row ref MUST be the same object in both FridgeSummaryHeader and
  // FridgeChipsDropdown or the click-outside exclusion is inert.
  const fridgeRowRef = useRef<HTMLDivElement>(null);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [foodSheetOpen, setFoodSheetOpen] = useState(false);
  // A real Swiggy dish photo, once the Food order sheet's search turns one up — free (no new Swiggy call), and
  // only an upgrade for the dish it was found for, so a later different recipe doesn't inherit a stale photo.
  const [swiggyHeroImage, setSwiggyHeroImage] = useState<{ dish: string; url: string } | null>(null);
  const closeDropdown = useCallback(() => setDropdownOpen(false), []);

  const dishName = state.recommendedMeal ?? '';
  const itemsToOrder = getItemsToOrder(state.checklist);

  // handleEvent()'s step2 branch — templates/index.html:4595-4598.
  const recSuggestion =
    state.suggestions.find(s => s.name === state.recommendedMeal) ?? state.suggestions[0];
  // step1 flips recipe mode straight into results while step2 is still
  // streaming, leaving several seconds with nothing on screen — the source
  // fills that gap with skeletons from step1 until each section's own event
  // lands (templates/index.html:4526-4527). awaiting_user_choice is the last
  // of those events, so it marks the end of the gap.
  const contentPending = !state.awaitingChoice && !state.scanError;

  // The action bar is on screen only on the Order tab once the plan is complete, and never under a sheet, the lightbox or
  // the photo scan screen. Hidden, it is inert too (see ActionBar).
  const barVisible = tab === 'order' && state.awaitingChoice && fridgeVisible && !orderSheetOpen && !foodSheetOpen && !lightboxOpen;
  const reservesBar = tab === 'order' && state.awaitingChoice && itemsToOrder.length > 0;

  const cookTime = recSuggestion?.prep_time_minutes ? `${recSuggestion.prep_time_minutes} min` : null;

  // A scan that failed before results ever showed is the error card and nothing else: whatever the stream delivered first
  // (e.g. a plan made without a fridge) must not render behind it. See lib/scanView.ts.
  if (showsOnlyErrorCard(state.phase, resultsAlreadyShown)) {
    return (
      <div className="wrap">
        <ScanStatusCard
          result={state.scanOutcome}
          resultsAlreadyShown={resultsAlreadyShown}
          hasPhoto={state.hasPhoto}
          onRetry={onResetToLanding}
          onConnectClick={onResultCardConnectClick}
        />
      </div>
    );
  }

  return (
    // data-covered: PhotoScanScreen is on top of this page (it is mounted early so the thumbnail is already in place for the
    // crossfade). A covered screen must not animate or paint: see the [data-covered] rules in results.module.css,
    // planning.module.css and IngredientChecklistCard.module.css.
    <div data-covered={fridgeVisible ? undefined : ''}>
      {/* The skeletons this covers (ChecklistSkeleton/ChoiceSkeleton) are
          aria-hidden — without this, a screen-reader user gets total
          silence for the several seconds step2 is still streaming. */}
      <p className="sr-only" aria-live="polite">{contentPending ? 'Loading your recipe…' : ''}</p>
      <div className={styles.resultStickyHeader}>
        <ResultTabBar
          activeTab={tab}
          onTabChange={onTabChange}
          onLockedClick={onLockedTabClick}
          recipeUnlocked={state.recipeTabUnlocked}
          recipeHasUnreadDot={recipeHasUnreadDot}
        />
      </div>

      <div className={`wrap screen-in ${reservesBar ? actionStyles.withBar : ''}`}>
        {/* Shared chrome — outside both panels, Order tab only. */}
        {tab === 'order' && dishName && (
          <div className={styles.revealIn}>
            <DishHeroSection
              dishName={dishName}
              servings={servings}
              cookTime={cookTime}
              fetchYoutubeFirstThumbnail={fetchYoutubeFirstThumbnail}
              swiggyImageUrl={swiggyHeroImage?.dish === dishName ? swiggyHeroImage.url : null}
              action={state.checklist.length > 0 && <SaveRecipeButton key={dishName} title={dishName} servings={servings} checklist={state.checklist} steps={state.cookingSteps} />}
            />
          </div>
        )}
        {/* Until the plan names a dish there is no hero: show progress in the hero's own footprint instead of a blank gap. */}
        {tab === 'order' && showsPlanningProgress(state) && <PlanningProgress hasPhoto={state.hasPhoto} />}

        {tab === 'order' && (
          <div>
            {/* Mounted from step1 on (well before the reveal ends, so it has
                settled into its final layout position by the time the
                crossfade starts) — but never rendered before step1 has ever
                fired. Keyed on step1Received, not detectedIngredients.length:
                a scan that genuinely finds zero ingredients still needs this
                row, so the user can open the dropdown and see the "Nothing
                detected, try again" card (FridgeChipsDropdown's own
                ingredients.length === 0 branch) instead of it being
                unreachable. */}
            {state.hasPhoto && state.step1Received && (
              <FridgeSummaryHeader
                rowRef={fridgeRowRef}
                visible={fridgeVisible}
                thumbUrl={heroPhotoUrl}
                ingredientCount={state.detectedIngredients.length}
                onOpenLightbox={() => setLightboxOpen(true)}
                onToggleDropdown={() => setDropdownOpen(o => !o)}
                dropdownOpen={dropdownOpen}
              >
                <FridgeChipsDropdown
                  ingredients={state.detectedIngredients}
                  matchedFridgeItems={state.matchedFridgeItems}
                  open={dropdownOpen}
                  onClose={closeDropdown}
                  onResetToLanding={onResetToLanding}
                  excludeRef={fridgeRowRef}
                />
              </FridgeSummaryHeader>
            )}

            {/* Only worth comparing when there's more than one option —
                templates/index.html:4585. */}
            {state.suggestions.length > 1 && (
              <MealSuggestionsSection
                suggestions={state.suggestions}
                recommendedMeal={state.recommendedMeal}
                onSelect={onSelectMeal}
                onCustomDish={onCustomDish}
                pending={state.replanPending}
                error={state.replanError}
              />
            )}

            {/* No recipe_ingredients → no checklist at all (lines 3219-3223). */}
            {state.checklist.length > 0 ? (
              <IngredientChecklistCard
                checklist={state.checklist}
                toggleChecklistItem={onToggleChecklistItem}
                onOpenProduct={onOpenProduct}
              />
            ) : (
              contentPending && <ChecklistSkeleton />
            )}

            {state.awaitingChoice ? (
              <ChoiceCard
                recommendedMeal={dishName}
                reasoning={state.reasoning}
                onOrderDish={() => setFoodSheetOpen(true)}
              />
            ) : null}

            <ScanStatusCard
              result={state.scanOutcome}
              resultsAlreadyShown={resultsAlreadyShown}
              hasPhoto={state.hasPhoto}
              onRetry={onResetToLanding}
              onConnectClick={onResultCardConnectClick}
            />
          </div>
        )}

        {tab === 'recipe' && (
          <div>
            <h1 className="sr-only">{dishName}</h1>
            {dishName && <YoutubeCarousel dishName={dishName} fetchVideos={fetchVideos} />}
            <RecipeStepsSection steps={state.cookingSteps} />
          </div>
        )}
      </div>

      <ActionBar visible={barVisible} itemsToOrder={itemsToOrder} onOrder={onOrderGroceries} />
      <FridgeLightbox open={lightboxOpen} imageUrl={heroPhotoUrl} onClose={() => setLightboxOpen(false)} />
      <FoodOrderSheet open={foodSheetOpen} dish={dishName} onClose={() => setFoodSheetOpen(false)} onDishImageFound={url => setSwiggyHeroImage({ dish: dishName, url })} />
      <InstamartOrderSheet
        open={orderSheetOpen}
        itemsToOrder={itemsToOrder}
        topUpSuggestions={state.topUpSuggestions}
        initialSelectedTopUpNames={initialSelectedTopUpNames}
        focusIngredient={focusIngredient}
        onClose={onCloseOrderSheet}
        onConnectClick={onSheetConnectClick}
      />
    </div>
  );
}
