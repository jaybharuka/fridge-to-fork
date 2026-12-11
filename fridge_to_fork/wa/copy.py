"""Every word the WhatsApp bot says, in one place so it can be read and approved at once. No em dashes (tests/test_wa_copy.py checks).

Titles and labels respect WhatsApp's limits: button title 20 characters, list row title 24, row description 72, list button label 20,
button body 1024, text and list body 4096. Dynamic text (dish names, ingredients, steps) goes through clean() first."""

HELP = (
    "I'm Fridge to Fork. Send a photo of your fridge (up to 3) and I'll tell you what you can cook. "
    "Or send a dish name and I'll give you the recipe.\n\n"
    "You can also say: help, start over, cancel or stop."
)
SEND_PHOTO_OR_DISH = "Send a photo of your fridge, or a dish name."
START_OVER = "Starting over. Send a photo of your fridge, or a dish name."
CANCELLED = "Cancelled. Send a photo or a dish name whenever you like."
STOPPED = "Okay. I won't message you again until you message me."
UNSUPPORTED = "I can only read text and photos."
EXPIRED = "That option expired."
STILL_WORKING = "Still working on it. I'll send the result here."
DISH_TOO_LONG = "That dish name is too long. Try a shorter one."

# photos
PHOTO_BODY = "Got photo {n} of 3. Scan now, or add another?"
ADD_PHOTO = "Send the next photo."
PHOTO_CAP = "That's 3 photos, the most I can read at once. Starting the scan."
PHOTO_TOO_BIG = "That photo is too big. Please send one under 5 MB."
PHOTO_BAD_TYPE = "I can read JPEG, PNG and WebP photos."
PHOTO_DOWNLOAD_FAILED = "I couldn't get that photo. Please send it again."
PHOTO_UNREADABLE = "We couldn't read that photo. Please send another."
REMIND_PHOTOS = "Send another photo, or tap Scan now."
BTN_SCAN_NOW = "Scan now"
BTN_ADD_PHOTO = "Add photo"

# scanning
SCAN_STARTED = "Looking at your fridge. This usually takes 30 to 60 seconds."
PLAN_STARTED = "Working out the recipe for {dish}. This usually takes 30 to 60 seconds."
PARTIAL = "So far I see: {items}."
INGREDIENTS = "Here is what I found in your fridge:\n{items}\n\nAn AI reads the photo, so check the list."
NO_INGREDIENTS = "I couldn't see any ingredients in that photo. Try a clearer photo, or send a dish name."
SCAN_STUCK = "Sorry, that took too long and I lost track of it. Tap Try again to start it again."
SCAN_LIMIT = "That's a lot of scans for one hour. Please try again a little later."
BUSY = "We're busy right now. Please try again in a minute."
SCAN_FAILED = "The scan didn't complete. It wasn't your photo. Please try again in a few minutes."
PLAN_FAILED = "We couldn't plan that dish just now. Please try again in a few minutes."
GENERIC_FAILED = "Something went wrong. Please try again."
BTN_TRY_AGAIN = "Try again"

# dishes and recipes
DISH_LIST_BODY = "Here is what you could cook. Pick one to see the recipe."
DISH_LIST_BUTTON = "Choose a dish"
REMIND_PICK = "Pick a dish from the list, or say start over."
ONLY_ONE_RECIPE = "That's the only recipe I have for it. Send another dish name, or say start over."
NO_FRIDGE_SCAN = "You haven't scanned your fridge, so everything is listed as something you need."
RECIPE_HEAD = "*{name}*\nFor 2 people, about {minutes} min."
RECIPE_HAVE = "You have: {items}"
RECIPE_NEED = "You need: {items}"
RECIPE_NEED_NONE = "You need: nothing, you have everything."
RECIPE_STAPLES = "Pantry basics assumed: {items}."
RECIPE_COST = "What's missing costs about ₹{price} (a rough estimate, not a Swiggy price)."
STEPS_HEAD = "How to make it:"
NEXT_BODY = "What next?"
BTN_ORDER = "Order missing"
BTN_OTHER = "Other dish"
BTN_START_OVER = "Start over"

# ordering stays in the web app
ORDER_LINK_BODY = "Ordering happens in the Fridge to Fork app, not in this chat. Open it to check your cart and order what's missing."
ORDER_LINK_BUTTON = "Open the app"
ORDER_NO_LINK = "Ordering happens in the Fridge to Fork app, not in this chat. Open the app to order what's missing."


def clean(text: object) -> str:
    """Model-written text with em and en dashes turned into plain hyphens and stray spaces trimmed."""
    return str(text).replace(chr(0x2014), "-").replace(chr(0x2013), "-").strip()


def cut(text: str, limit: int) -> str:
    """Hard cut to `limit` characters (WhatsApp rejects longer titles and descriptions)."""
    return text if len(text) <= limit else text[:limit].rstrip()


def join_names(names: list[str], limit: int = 25) -> str:
    names = [clean(n) for n in names if clean(n)]
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" and {len(names) - limit} more"
    return ", ".join(names)
