"""The scan pipeline, as an async generator of event dicts.

Moved out of app.py's /api/scan without changing what it yields (tests/test_scan_event_sequence.py holds the recorded sequences). The web route
wraps each event as SSE; the WhatsApp channel (fridge_to_fork/wa) reads the same events. This module holds no login and no request: a
caller that needs auth handling reacts to the `auth_required` event.
"""

import asyncio
import os
import queue
import tempfile
import threading
import time
from collections.abc import AsyncIterator, Callable, Sequence

import httpx

from . import gemini_resilience as resilience
from .models import FridgeContents, MealSuggestion
from .step1_fridge_vision import UnreadablePhoto, identify_ingredients
from .step2_meal_planner import generate_top_up_suggestions, plan_meals_stream

STEP1_TIMEOUT_SECONDS = 60.0
SCAN_FAILED_MESSAGE = "The scan didn't complete. This is not your photo. Please try again in a few minutes."
UNREADABLE_PHOTO_MESSAGE = "We couldn't read that photo, try another"
PLAN_FAILED_MESSAGE = "We couldn't plan a dish just now. Please try again in a few minutes."

# How often the vision wait wakes up to forward first-look events (step1_partial). Completion itself is not polled.
FIRST_LOOK_POLL_SECONDS = 0.25


def _ascii_safe(value) -> str:
    """
    ASCII-only string repr for logging arbitrary LLM output (emoji, etc.)
    to stdout: printing raw Unicode crashes on Windows consoles (cp1252)
    or gets silently corrupted when stdout is a redirected/non-TTY stream.
    """
    return str(value).encode("ascii", errors="backslashreplace").decode("ascii")


def _serialize_recipe_ingredients(ingredients: list) -> list[dict]:
    return [
        {
            "name": ri.name,
            "quantity": ri.quantity,
            "estimated_price_inr": ri.estimated_price_inr,
            "found_in_fridge": ri.found_in_fridge,
            "is_staple": ri.is_staple,
            "category": ri.category,
        }
        for ri in ingredients
    ]


def _serialize_suggestion(s: MealSuggestion) -> dict:
    """Full per-suggestion payload for the step2 SSE event — every suggestion
    carries its own recipe_ingredients/cooking_steps (step2_meal_planner.py's
    single meal-planning call already generates a complete recipe for each
    one, not just the recommended dish; _enrich_recipe_ingredients() already
    classifies/derives missing_ingredients+total_order_price_inr+
    matched_fridge_items for every suggestion too), so the frontend can
    switch its active suggestion instantly with zero extra backend calls."""
    return {
        "name": s.name,
        "description": s.description,
        "cuisine": s.cuisine,
        "can_cook_now": s.can_cook_now,
        "missing_ingredients": s.missing_ingredients,
        "prep_time_minutes": s.prep_time_minutes,
        "recipe_ingredients": _serialize_recipe_ingredients(s.recipe_ingredients or []),
        "cooking_steps": s.cooking_steps or [],
        "total_order_price_inr": s.total_order_price_inr,
        "matched_fridge_items": s.matched_fridge_items or [],
    }


def run_plan_meals_stream(fridge, target_dish, servings, q: "queue.Queue", preferences=None) -> None:
    """
    Runs plan_meals_stream() (a blocking generator) on a background thread
    and forwards each ("partial"|"result", payload) item into `q`, so the
    async scan pipeline can consume it via asyncio.to_thread(q.get)
    without blocking the event loop.
    """
    try:
        extra = {"preferences": preferences} if preferences else {}
        for kind, payload in plan_meals_stream(fridge, target_dish=target_dish, servings=servings, **extra):
            q.put((kind, payload))
    except Exception as e:
        q.put(("error", e))
    finally:
        q.put(("done", None))


def _log_first_look_sent(event: dict, started: float) -> None:
    """One line per step1_partial actually emitted: which photo, how many items, and seconds since the scan started."""
    print(
        f"[STEP1] first_look sent: photo {event.get('photo_index')}/{event.get('photo_count')} "
        f"items={len(event.get('ingredients') or [])} t={time.time() - started:.2f}s"
    )


async def scan_events(
    photos: Sequence[tuple[bytes, str]],
    *,
    target_dish: str | None = None,
    mode: str | None = None,
    servings: int = 2,
    pref_kwargs: dict | None = None,
    identify: Callable = identify_ingredients,
    top_up: Callable = generate_top_up_suggestions,
    plan_runner: Callable = run_plan_meals_stream,
    step1_timeout: float | None = None,
) -> AsyncIterator[dict]:
    """Yield the scan's events in order. `photos` are (bytes, file suffix); `mode="recipe"` skips vision. The keyword callables default to
    the real Gemini steps; callers (the web route, tests) pass their own."""
    pref_kwargs = pref_kwargs or {}
    step1_timeout = STEP1_TIMEOUT_SECONDS if step1_timeout is None else step1_timeout
    t_total = time.time()
    tmp_paths: list[str] = []
    fridge = None
    top_up_task = None
    vision_task = None
    plan_sent = False
    try:
        if mode == "recipe":
            # ── Step 1: No fridge data at all — recipe checklist starts
            #    with everything marked missing until the user checks
            #    off items or scans their fridge from inside the card ──
            yield {"type": "progress", "step": 1, "message": "Preparing your recipe…"}
            fridge = FridgeContents(
                ingredients=[],
                raw_description="No fridge scan yet. Every ingredient starts as missing until you check off what you have.",
            )
            yield {
                "type": "step1",
                "raw_description": fridge.raw_description,
                "ingredients": [],
                "source": "recipe",
            }
        else:
            for content, suffix in photos:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                    tmp.write(content)
                    tmp_paths.append(tmp.name)

            # ── Step 1: Vision — each photo gets its own wide + deep Gemini pass (see identify_ingredients()) ──
            yield {"type": "progress", "step": 1, "message": "Scanning your fridge with AI vision…"}
            t_vision = time.time()
            vision_timed_out = False
            # "First look": identify_ingredients() reports each photo's pass-1 items through this queue while it keeps
            # running in its thread, and they go out as step1_partial events. Purely additive: the final step1 below
            # is unchanged (an old client ignores the new event type).
            first_look_q: queue.Queue = queue.Queue()
            vision_task = asyncio.ensure_future(asyncio.to_thread(
                identify, tmp_paths, target_dish or "",
                on_pass1=lambda items, photo_index, photo_count: first_look_q.put(
                    {"type": "step1_partial", "ingredients": items, "photo_index": photo_index, "photo_count": photo_count}
                ),
            ))
            try:
                # Same hard limit as before (a hung Gemini call must not hang the whole scan), checked against the
                # same start time; the loop only adds a short wake-up to forward queued first-look events.
                while True:
                    while not first_look_q.empty():
                        early_event = first_look_q.get_nowait()
                        _log_first_look_sent(early_event, t_total)
                        yield early_event
                    remaining = step1_timeout - (time.time() - t_vision)
                    if remaining <= 0:
                        raise asyncio.TimeoutError
                    done, _ = await asyncio.wait({vision_task}, timeout=min(FIRST_LOOK_POLL_SECONDS, remaining))
                    if done:
                        break
                while not first_look_q.empty():
                    early_event = first_look_q.get_nowait()
                    _log_first_look_sent(early_event, t_total)
                    yield early_event
                fridge = vision_task.result()
            except asyncio.TimeoutError:
                vision_task.cancel()  # the thread itself keeps running (it cannot be stopped); this just detaches it
                print(f"[STEP1 TIMEOUT] identify_ingredients exceeded {step1_timeout:g}s ({time.time() - t_vision:.2f}s), stopping the scan")
                vision_timed_out = True
                fridge = FridgeContents(ingredients=[])
            except resilience.GeminiCallFailed as e:
                # Not an empty fridge: nothing looked at the photo. No step1, so nothing claims it was scanned.
                print(f"[STEP1 FAILED] no vision answer ({e.kind}), stopping the scan")
                yield {"type": "error", "kind": "scan_failed", "message": SCAN_FAILED_MESSAGE}
                return
            except UnreadablePhoto:
                yield {"type": "error", "kind": "photo_unreadable", "message": UNREADABLE_PHOTO_MESSAGE}
                return
            except Exception as e:
                import traceback
                print(f"[STEP1 ERROR] identify_ingredients failed: {e}")
                traceback.print_exc()
                raise  # re-raise so the outer handler catches it
            print(f"[TIMING] identify_ingredients: {time.time() - t_vision:.2f}s")
            yield {
                "type": "step1",
                "raw_description": fridge.raw_description,
                "ingredients": [
                    {
                        "name": i.name,
                        "quantity": i.quantity or "",
                        "confidence": round(i.confidence * 100),
                    }
                    for i in sorted(fridge.ingredients, key=lambda x: -x.confidence)
                ],
                **({"timed_out": True} if vision_timed_out else {}),
                **({"early_superseded": fridge.early_superseded} if getattr(fridge, "early_superseded", None) else {}),
            }
            if vision_timed_out:
                # Stop here. Planning on an empty fridge produced a plan that looked real ("9 of 17 ingredients" is
                # just the staples) and told the user to order things they already had, rendered under the error
                # (2026-10-02 live incident), and burned Gemini/Swiggy calls on a plan nobody could trust. The client
                # turns this step1 into the honest "scan didn't complete" error; the recipe-only flow never gets here.
                return

        # ── Step 2: Meal planning ───────────────────────────────────────
        if target_dish:
            yield {"type": "progress", "step": 2, "message": f"Evaluating '{target_dish}'…"}
        else:
            yield {"type": "progress", "step": 2, "message": "Planning your meals…"}

        try:
            plan = None
            t_plan = time.time()
            first_token_seen = False
            stream_queue: queue.Queue = queue.Queue()
            threading.Thread(
                target=plan_runner,
                args=(fridge, target_dish, servings, stream_queue),
                kwargs=pref_kwargs,
                daemon=True,
            ).start()
            while True:
                kind, payload = await asyncio.to_thread(stream_queue.get)
                if kind == "partial":
                    if not first_token_seen:
                        first_token_seen = True
                        print(f"[TIMING] plan_meals_stream_first_token: {time.time() - t_plan:.2f}s")
                    yield {"type": "step2_partial", "text": payload}
                elif kind == "result":
                    plan = payload
                    # top_up() needs the resolved
                    # recommended_meal (with its enriched
                    # missing_ingredients) and decision, so it can't
                    # start any earlier than this — but from here on it
                    # can run in the background while we yield step2/
                    # awaiting_user_choice, instead of waiting until
                    # after both to start it.
                    if plan.recommended_meal is not None:
                        top_up_task = asyncio.create_task(
                            asyncio.to_thread(
                                top_up,
                                fridge, plan.recommended_meal, plan.decision,
                                **pref_kwargs,
                            )
                        )
                elif kind == "error":
                    raise payload
                elif kind == "done":
                    break
            print(f"[TIMING] plan_meals_stream_complete: {time.time() - t_plan:.2f}s")
            if plan is None:
                raise RuntimeError("the plan stream ended without a plan")
        except Exception as e:
            print(f"[STEP2 ERROR] plan_meals failed: {e}")
            if not isinstance(e, resilience.GeminiCallFailed):
                import traceback
                traceback.print_exc()
            # No canned recipe: it read as a real result ("Nothing, you have everything") during an outage.
            yield {"type": "error", "kind": "plan_failed", "message": PLAN_FAILED_MESSAGE}
            return

        yield {
            "type": "step2",
            "decision": plan.decision.value,
            "recommended_meal": plan.recommended_meal.name if plan.recommended_meal else None,
            "reasoning": plan.reasoning,
            "suggestions": [_serialize_suggestion(s) for s in plan.suggestions],
            "recipe_ingredients": _serialize_recipe_ingredients(
                plan.recommended_meal.recipe_ingredients
                if plan.recommended_meal
                and getattr(plan.recommended_meal, "recipe_ingredients", None)
                else []
            ),
            "cooking_steps": (
                plan.recommended_meal.cooking_steps
                if plan.recommended_meal
                and getattr(plan.recommended_meal, "cooking_steps", None)
                else []
            ),
            "matched_fridge_items": plan.matched_fridge_items or [],
        }

        # ── Step 3: let the user choose — no AI recommendation ──────────
        yield {
            "type": "awaiting_user_choice",
            "reasoning": plan.reasoning,
            "recommended_meal": plan.recommended_meal.name if plan.recommended_meal else None,
            "missing_ingredients": (
                plan.recommended_meal.missing_ingredients if plan.recommended_meal else []
            ),
            "total_order_price_inr": (
                plan.recommended_meal.total_order_price_inr if plan.recommended_meal else 0
            ),
        }
        plan_sent = True

        # ── Top-up suggestions — best-effort upsell, never blocks the choice
        # above. top_up_task was already started in the background the
        # moment the plan resolved (see the "result" branch above), so
        # this is usually just picking up an already-finished result
        # rather than paying for the call sequentially here. Falls back
        # to running it now if that background start didn't happen
        # (e.g. plan came from the local fallback, not the stream). ──
        if plan.recommended_meal is not None:
            t_topup = time.time()
            if top_up_task is not None:
                top_up_suggestions = await top_up_task
            else:
                top_up_suggestions = await asyncio.to_thread(
                    top_up, fridge, plan.recommended_meal, plan.decision, **pref_kwargs
                )
            print(f"[TIMING] top_up_call: {time.time() - t_topup:.2f}s")
            print(f"[TOP_UP] Generated {len(top_up_suggestions)} suggestions: {_ascii_safe(top_up_suggestions)}")
            if top_up_suggestions:
                yield {"type": "top_up", "suggestions": top_up_suggestions}

        print(f"[TIMING] TOTAL: {time.time() - t_total:.2f}s")
        yield {"type": "complete"}

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            # The web route also clears its session on this event; the pipeline itself holds no login.
            yield {"type": "auth_required", "message": "Session expired, reconnect Swiggy"}
        else:
            yield {"type": "error", "message": f"Order service error: {exc.response.status_code}"}

    except Exception:
        import traceback
        traceback.print_exc()
        if plan_sent:  # a real plan is on screen; only something after it (add-ons) broke
            yield {"type": "complete"}
        else:
            yield {"type": "error", "message": "Unable to complete analysis."}
    finally:
        for tmp_path in tmp_paths:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        # If an exception hit before the top_up section ever awaited
        # this, don't leave the background thread's task dangling.
        if top_up_task is not None and not top_up_task.done():
            top_up_task.cancel()
        if vision_task is not None and not vision_task.done():
            vision_task.cancel()  # the client left mid-vision; detach (the thread cannot be stopped)
