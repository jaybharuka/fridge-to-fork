"""Every word the WhatsApp bot says, in one place so it can be read and approved at once. No em dashes (tests/test_wa_copy.py checks).

Titles and labels respect WhatsApp's limits: button title 20 characters, list row title 24, row description 72, list button label 20,
button body 1024, text and list body 4096. Dynamic text (dish names, ingredients, steps) goes through clean() first."""

HELP = (
    "I'm Fridge to Fork. Send a photo of your fridge (up to 3) and I'll tell you what you can cook. "
    "Or send a dish name and I'll give you the recipe.\n\n"
    "You can also say: menu, saved, preferences, budget 300, my orders, logout, start over, cancel or stop."
)
HELP_LATER = "Anything else, say menu."
SEND_PHOTO_OR_DISH = "Send a photo of your fridge, or a dish name."
START_OVER = "Starting over. Send a photo of your fridge, or a dish name."
CANCELLED = "Cancelled. Send a photo or a dish name whenever you like."
STOPPED = "Okay. I won't message you again until you message me."
STOPPED_DISCONNECTED = "Okay. I've disconnected your Swiggy account too. I won't message you again until you message me."
LONG_PAUSE = "Our last chat expired after a long pause, so that option no longer works. Send a photo of your fridge or a dish name to start again."
RESTARTED_SCAN = "I lost track of that scan when I restarted. Please send it again."
RESTARTED_PHOTOS = "I'd lost your photos when I restarted. Please send them again."
EMOJI_ONLY = "Send a photo of your fridge, or a dish name."
VOICE_NOT_SUPPORTED = "I can't listen to voice notes yet. Please type it, or send a photo."
TOO_LONG_TEXT = "That message is too long for me. Send a dish name, or a photo of your fridge."
NOT_IN_GROUPS = ""  # group chats get no reply at all
PHOTO_AND_TEXT = "Got your photo. I'm ignoring the text that came with it."
ASK_PHOTO_FIRST = "Send a photo of your fridge first, or a dish name."
NOTHING_TO_GO_BACK = "There's nothing to go back to. Send a photo of your fridge, or a dish name."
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
DISH_LIST_WITH_FOUND = "Here is what I found in your fridge:\n{items}\n\nAn AI reads the photo, so check the list.\n\nPick a dish to see the recipe."
DISH_LIST_BUTTON = "Choose a dish"
REMIND_PICK = "Pick a dish from the list, or say start over."
ONLY_ONE_RECIPE = "That's the only recipe I have for it. Send another dish name, or say start over."
NO_FRIDGE_SCAN = "You haven't scanned your fridge, so everything is listed as something you need."
RECIPE_HEAD = "*{name}*\nFor {servings} {people}, about {minutes} min."
RECIPE_HAVE = "*You have:* {items}"
RECIPE_NEED = "*You need:* {items}"
RECIPE_NEED_NONE = "*You need:* nothing, you have everything."
RECIPE_STAPLES = "Pantry basics assumed: {items}."
STEPS_HEAD = "*How to make it*"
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


# ---- menu, preferences, saved recipes ---------------------------------------------------------------------------------------
MENU_BODY = "What would you like to do?"
MENU_BUTTON = "Choose"
MENU_ROWS = [("scan", "Scan my fridge", "Send a photo, I'll find dishes"), ("dish", "Get a recipe", "Send a dish name"),
             ("saved", "Saved recipes", "Cook one again"), ("prefs", "Preferences", "Diet, spice and servings"),
             ("orders", "My orders", "See where your orders are"), ("help", "Help", "What I can do")]
MENU_SCAN = "Send a photo of your fridge (up to 3)."
MENU_DISH = "Send the name of a dish."

PREFS_BODY = "Your preferences:\nDiet: {diet}\nSpice: {spice}\nServings: {servings}\nBudget: {budget}\nPictures: {pictures} (say pictures {other})\n\nWhat would you like to change?"
PREFS_NOT_SAVED_HERE = "\n\n(I can't keep these after a restart yet.)"
PREF_BTN_DIET, PREF_BTN_SPICE, PREF_BTN_SERVINGS = "Diet", "Spice", "Servings"
PREF_NONE, PREF_NO_BUDGET = "No preference", "none"
DIET_BODY = "Which diet should I follow?"
DIET_LABELS = {"veg": "Vegetarian", "jain": "Jain", "eggless": "Eggless", "none": "No preference"}
SPICE_BODY = "How spicy?"
SPICE_LABELS = {"mild": "Mild", "medium": "Medium", "hot": "Hot", "none": "No preference"}
SERVINGS_BODY = "How many people do you usually cook for?"
PREF_SET = "Done. {what} is now {value}."
PREF_BAD_SERVINGS = "Servings can be 1 to 8."
PREF_BAD_CHOICE = "I didn't get that. Try diet veg, diet jain, diet eggless, spice mild, spice medium, spice hot or servings 4."
BUDGET_SET = "Budget set to ₹{amount}. I'll tell you if a cart goes over it."
BUDGET_CLEARED = "Budget removed."
BUDGET_BAD = "Say budget and an amount, for example: budget 300. Say budget none to remove it."

SAVE_BTN = "Save recipe"
SAVED_OK = "Saved. Say saved to find it again."
SAVED_DUP = "Updated your saved copy of {name}."
SAVED_FULL = "You have 20 saved recipes, which is the most I can keep. Delete one first: say saved."
SAVED_EMPTY = "You haven't saved any recipes yet. Open a recipe and tap Save recipe."
SAVED_LIST_BODY = "Your saved recipes. Pick one to open it."
SAVED_LIST_BUTTON = "Saved recipes"
SAVED_ROW_DESC = "{n} ingredients, for {servings} {people}"
SAVED_HEAD = "*{name}*\nFor {servings} {people}."
SAVED_INGREDIENTS = "Ingredients: {items}"
SAVED_BTN_ORDER, SAVED_BTN_DELETE, SAVED_BTN_BACK = "Order these", "Delete", "Back"
SAVED_DELETE_ASK = "Delete {name} from your saved recipes?"
SAVED_DELETE_YES, SAVED_DELETE_NO = "Yes, delete", "Keep it"
SAVED_DELETED = "Deleted."
SAVED_GONE = "That recipe isn't saved anymore."

DELETE_DATA_ASK = ("This deletes everything I keep about you: your preferences, saved recipes and your Swiggy connection. "
                   "It can't be undone. Delete it all?")
DELETE_DATA_YES, DELETE_DATA_NO = "Yes, delete all", "No, keep it"
DELETE_DATA_DONE = "Done. I've deleted your preferences, saved recipes and Swiggy connection. Message me any time to start fresh."
DELETE_DATA_KEPT = "Okay, I've kept everything."

# ---- Swiggy login ----------------------------------------------------------------------------------------------------------
NEEDS_PERSISTENCE = "Ordering through this chat isn't switched on yet. Open the Fridge to Fork app to order what's missing."
LOGIN_BODY = ("To order, connect your Swiggy account. Tap the button and log in to Swiggy. It will show you a 6-digit code: "
              "type that code here to finish. The link works once and expires in 10 minutes.")
LOGIN_EXPIRED_BODY = ("Your Swiggy login has expired (they last about 5 days). Tap the button to connect again, then type the 6-digit code "
                      "it shows you here. The link works once and expires in 10 minutes.")
LOGIN_BUTTON = "Connect Swiggy"
LOGIN_NO_LINK = "I can't make a login link right now. Please try again in a few minutes."
CODE_WAITING = "I'm waiting for the 6-digit code from the Swiggy login page. Type it here, or say cancel."
CODE_OK = "Connected to Swiggy. It lasts about 5 days. Say logout to disconnect any time."
CODE_WRONG = "That code isn't right. {left} {tries} left."
CODE_LOCKED = "Too many wrong codes, so I've cancelled that login. Start again whenever you like."
CODE_NONE = "I'm not waiting for a code. Say my orders or order missing items to connect."
CODE_BAD_TOKEN = "That login link didn't work. Please start again."
LOGGED_OUT = "Disconnected from Swiggy. Your saved recipes and preferences are still here."
NOT_CONNECTED = "You're not connected to Swiggy."

# ---- ordering (stops at the cart) ------------------------------------------------------------------------------------------
ORDER_NOTHING_MISSING = "You have everything for this one, so there's nothing to order."
ORDER_PICK_ADDRESS = "Where should it be delivered?"
ORDER_ADDRESS_BUTTON = "Choose address"
ORDER_NO_ADDRESS = "You have no saved address on Swiggy. Add one in the Swiggy app, then try again."
ORDER_ADDRESS_USING = "Delivering to {label}."
ORDER_SEARCHING = "Checking Instamart for {n} items. This takes a few seconds."
ORDER_ITEMS_HEAD = "For {name}, at {label}:"
ORDER_ITEM_LINE = "{n}. {name} ({size}) x{qty}: ₹{price}"
ORDER_ITEM_LINE_NOSIZE = "{n}. {name} x{qty}: ₹{price}"
ORDER_NOT_FOUND = "Not on Instamart: {items}."
ORDER_NOTHING_FOUND = "I couldn't find any of these on Instamart near you, so there's nothing to order."
ORDER_SUBTOTAL = "Items: about ₹{total}. Delivery and fees come after the cart is built."
ORDER_EDIT_HINT = "To edit: change 2, remove 2 or qty 2 3."
ORDER_BUILD_ASK = "Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order."
ORDER_BTN_BUILD, ORDER_BTN_CANCEL = "Build cart", "Cancel"
ORDER_CANCELLED = "Okay, I haven't touched your Swiggy cart."
ORDER_BUILDING = "Building your Swiggy cart. This takes a few seconds."
ORDER_UPDATING = "Updating your Swiggy cart."
CART_HEAD = "Your cart at {label}:"
CART_ITEM_LINE = "{n}. {name} x{qty}: ₹{price}"
CART_TOTAL = "{label}: {total}"
CART_ADJUST = "{text}"
CART_BLOCKED = "Heads up: {text}"
CART_READY = "Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here."
CART_APP_ALT = "Or finish in the Fridge to Fork app:"
BUDGET_UNDER = "That's within your ₹{budget} budget."
BUDGET_OVER = "That's ₹{diff} over your ₹{budget} budget."
CART_EDIT_HINT = "To edit: change 2, remove 2 or qty 2 3."
CART_NEXT_BODY = "What next?"
CART_ROW_OFFERS, CART_ROW_SWAPS, CART_ROW_APP, CART_ROW_DONE = "See offers", "Cheaper options", "Open Fridge to Fork", "Done"
OFFERS_BODY = "Offers you can use on this cart. Pick one to apply it."
OFFERS_BUTTON = "Offers"
OFFERS_NONE_FOR_CART = "None of Swiggy's offers apply to this cart right now."
OFFERS_UNAVAILABLE = "Offers aren't available right now."
OFFER_APPLIED = "Applied {title}. {saving}New total: {total}."
OFFER_SAVING = "You save ₹{amount}. "
SWAPS_BODY = "These cheaper options would bring it down. Pick one to swap."
SWAPS_BUTTON = "Cheaper options"
SWAPS_NONE = "I couldn't find anything cheaper for these items."
SWAP_ROW = "{to_size} instead of {from_size}, saves about ₹{saving}"
SWAP_DONE = "Swapped {from_name} for {to_name}. Same quantity: {qty} x {to_size} instead of {qty} x {from_size}."
CHANGE_BODY = "Options for {name}. Pick one."
CHANGE_BUTTON = "Options"
CHANGE_NONE = "There are no other options for that item."
EDIT_BAD_NUMBER = "I don't see an item {n}. Say a number from the list."
EDIT_BAD_QTY = "Say qty, the item number and a quantity, for example: qty 2 3."
EDIT_NOTHING_LEFT = "That was the last item, so there's nothing to order. Send a photo or a dish name."
ORDER_EXPIRED_FLOW = "That order has expired. Pick the dish again to start it."
SWIGGY_OUTAGE = "Swiggy isn't answering right now, so I couldn't finish. Please try again in a few minutes."
SWIGGY_FAILED = "{message}"

ORDERS_NONE = "You have no orders on Swiggy yet."
ORDERS_HEAD = "Your latest orders:"
ORDER_ROW = "{n}. {items}: {status}"
ORDERS_NOTE = "Status comes straight from Swiggy."
ORDERS_UNAVAILABLE = "I couldn't read your orders just now. Please try again in a few minutes."

APP_LINK_BODY = "Open the Fridge to Fork app to finish or check your order."


def people(n: int) -> str:
    return "person" if n == 1 else "people"

PHOTO_REPEATED = "I already have that photo. Send a different one, or tap Scan now."
PHOTO_BODY_CAPTION = "Got photo {n} of 3. I only read the photo, not the caption. Scan now, or add another?"
NEXT_BUTTON = "What next"

CART_NOT_READY = "Your cart is in your Swiggy account, but Swiggy won't let you check out yet. See the heads up above. I can't place the order from here."
EDIT_BAD_QTY_RANGE = "I can add 1 to {max} of that."
ORDERS_WAIT = "Checking your orders. This takes a few seconds."
ADDRESS_FORGOTTEN = "Okay, I'll ask where to deliver next time you order."


# ---- phase 2b: money formatting ---------------------------------------------------------------------------------------------
import re as _re

_NUM = _re.compile(r"\d+(?:\.\d+)?")


def rupees(value: object) -> str:
    """One way to write an amount: '₹103', '₹35.70', '-₹20'. Text without a number ('FREE') is kept as Swiggy wrote it."""
    text = str(value if value is not None else "").strip()
    m = _NUM.search(text.replace(",", ""))
    if not m:
        return text
    n = float(m.group(0))
    sign = "-" if _re.match(r"^\s*[-−–]", text) else ""
    return f"{sign}₹{n:,.0f}" if n.is_integer() else f"{sign}₹{n:,.2f}"


def bill_label(label: object) -> str:
    text = " ".join(str(label or "").split()).rstrip(":").strip()
    return text[:1].upper() + text[1:]


# ---- phase 2b: the cart, with buttons ---------------------------------------------------------------------------------------
CART_HEAD = "*Your cart* at {label}"
CART_ITEM_LINE = "{n}. {name} x{qty}: {price}"
CART_BILL_LINE = "{label}: {value}"
CART_TOTAL = "*{label}:* {total}"
CART_FOOT_COD = "Pay on delivery is available. Place the order here, or pay in the Swiggy app."
CART_FOOT_READY = "Your cart is ready in the Swiggy app. Open Swiggy to check out."
CART_FOOT_OVER_CAP = "Orders above ₹{cap} are paid in the Swiggy app. Your cart is ready there."
CART_FOOT_DAILY = "You've reached today's limit for orders placed here. Your cart is ready in the Swiggy app."
CART_FOOT_NO_COD = "Pay on delivery isn't available for this cart. Your cart is ready in the Swiggy app, where you can pay."
CART_FOOT_NOT_READY = "Swiggy won't let you check out yet. See the heads up above."
BTN_PLACE, BTN_PAY_SWIGGY, BTN_EDIT_ITEMS = "Place order", "Pay in Swiggy", "Edit items"
ORDER_BTN_EDIT = "Edit items"
PAY_IN_SWIGGY = "Your cart is ready in the Swiggy app. Open Swiggy, check the cart and pay there.\nPowered by Swiggy"

# ---- phase 2b: placing an order ---------------------------------------------------------------------------------------------
CONFIRM_HEAD = "*Confirm your order*"
CONFIRM_LINE_DELIVER = "Deliver to: {label}"
CONFIRM_LINE_PAY = "Payment: Pay on delivery"
CONFIRM_ASK = "This will place a real order."
BTN_CONFIRM, BTN_CONFIRM_CANCEL = "Confirm and order", "Cancel"
CONFIRM_CANCELLED = "Okay, I haven't ordered anything. Your cart is still in the Swiggy app."
CONFIRM_NEED_TAP = "To place this order, tap Confirm and order, or send CONFIRM {amount}."
CONFIRM_WRONG_AMOUNT = "That amount doesn't match this order. To place it, send CONFIRM {amount}, or tap Confirm and order."
CONFIRM_NOT_ACTIVE = "There's no order waiting for confirmation."
CONFIRM_EXPIRED = "That confirmation expired, so nothing was ordered. Here is your cart again."
CONFIRM_USED = "I'm already handling that order. Send my orders in a moment to see it."
CONFIRM_BLOCKED = "I'm not sure whether your last order went through, so I won't start another one yet. Check the Swiggy app, or send my orders."
ORDERING_OFF = "Ordering here isn't switched on. Please pay in the Swiggy app."
ORDER_OVER_CAP = "This order is above the ₹{cap} limit for ordering here. Please pay in the Swiggy app."
ORDER_DAILY_CAP = "You've reached today's limit for orders placed here. Please pay in the Swiggy app."
ORDER_NO_COD = "Pay on delivery isn't available for this cart right now. Please pay in the Swiggy app."
ORDER_CART_CHANGED = "Your cart changed since you reviewed it, so I didn't order. Please check the new total."
ORDER_BLOCKED_CART = "Swiggy won't take this cart yet: {reason}"
ORDER_PLACING = "Placing your order. This takes a few seconds."
ORDER_CHECKING = "Checking your cart with Swiggy."
PLACED = "*Order placed.*\n{ids}\nPay on delivery: {total}{eta}\nPowered by Swiggy"
PLACED_ETA = "\nDelivery: {eta}"
PLACED_IDS_ONE, PLACED_IDS_MANY = "Order {ids}", "Orders {ids}"
BTN_TRACK, BTN_DONE = "Track order", "Done"
UNKNOWN_ORDER = ("I couldn't confirm whether your order went through. Please check the Swiggy app, or send my orders. "
                 "I won't try again, so nothing gets ordered twice.")
BTN_CHECK_ORDERS = "Check my orders"
FAILED_ORDER = "The order wasn't placed. {reason} Nothing was ordered."
NOT_SENT_ORDER = "I couldn't reach Swiggy, so nothing was ordered."
BTN_TRY_AGAIN = "Try again"
PENDING_ORDER = "Swiggy asked for a payment, which I can't do here. Open Swiggy to check the order and pay there."
CHECKOUT_BUSY = "An order is already being placed. Give it a moment."
RECON_PLACED = "Good news: I found your earlier order ({ids}). It did go through."
RECON_CLEARED = ("I couldn't find an order from your last attempt, so I've let it go. "
                 "Please look in the Swiggy app before ordering again, in case it was delivered already.")
TRACK_NONE = "I can't read the status of that order right now. Check the Swiggy app."
TRACK_LINE = "{ids}: {status}"

# ---- phase 2b: editing items with buttons -----------------------------------------------------------------------------------
EDIT_BODY = "Which item do you want to change?"
EDIT_BUTTON = "Items"
EDIT_ROW_BACK = "Back to cart"
ITEM_BODY = "{name}\nx{qty}: {price}"
BTN_QTY, BTN_SWAP, BTN_REMOVE = "Quantity", "Swap", "Remove"
QTY_BODY = "How many of {name}?"
QTY_BUTTON = "Quantity"
QTY_MORE = "Need more? Send qty {n} and a number."
EDIT_GONE = "That item isn't there any more."
BTN_ITEM_BACK = "Back"
BTN_ORDER_HERE, BTN_CHANGE_ADDRESS = "Order here", "Change"
DELIVERING_TO = "Delivering to {label}."
GENTLE_RESET = "No problem. Send a photo of your fridge or a dish name whenever you like."

# ---- phase 2b: welcome, popular dishes, order again ------------------------------------------------------------------------
WELCOME = ("Hi, I'm Fridge to Fork. Send a photo of your fridge and I'll find what you can cook, or tell me a dish.\n\n"
           "Also: saved, preferences, my orders, order again, help.")
WELCOME_SCAN, WELCOME_DISH, WELCOME_POPULAR = "Scan my fridge", "Type a dish", "Popular dishes"
# The same six dishes as the web landing page (frontend/components/landing/PopularDishes.tsx); a test keeps them in step.
POPULAR_DISHES = [("Butter Chicken", "North Indian"), ("Matar Pulao", "Rice"), ("Dal Makhani", "North Indian"), ("Paneer Tikka", "Starter"),
                  ("Biryani", "Rice"), ("Poha", "Breakfast")]
POPULAR_BODY = "Popular right now. Pick one for the recipe."
POPULAR_BUTTON = "Dishes"
AGAIN_BODY = "Which order do you want again? I'll look for the same items on Instamart."
AGAIN_BUTTON = "Recent orders"
AGAIN_NONE = "You have no earlier orders to repeat."
AGAIN_TITLE = "Your earlier order"
BTN_ORDER_AGAIN = "Order again"

# ---- add any item, and pictures ---------------------------------------------------------------------------------------------
ADD_SEARCHING = "Looking for {name} on Instamart."
ADD_PICK_BODY = "Instamart has these for {name}. Pick one to add{qty}.\nPowered by Swiggy"
ADD_PICK_QTY = " ({n} packs)"
ADD_BUTTON = "Choose item"
ADD_ROW_BACK = "Never mind"
ADD_NONE = "I couldn't find {name} on Instamart. Try a different word."
ADD_ALL_OUT = "{name} is out of stock on Instamart right now. Try a different word."
ADD_FAILED = "I couldn't search right now, try again in a moment. Your cart is unchanged."
ADD_RATE = "That's a lot of searches at once. Give it a minute, then try again."
ADD_CAP = "Your cart is full. Swiggy takes at most {cap} different items at once."
ADD_ADDED = "Added {name}."
ADD_BUMPED = "{name} is now x{qty}."
ADD_NEVERMIND = "Okay, nothing added."
PANTRY_BTN = "Add pantry items"
PANTRY_BODY = "Which pantry item do you want to add? I'll look it up on Instamart."
PANTRY_BUTTON = "Pantry items"
PANTRY_MORE = "More"
PICS_ON = "Okay, your cart will show pictures."
PICS_OFF = "Okay, no pictures. Your cart will be text only."
PIC_CAPTION = "{name}\nx{qty}: {price}"
PIC_MORE = "Pictures for the first {shown} items, and {n} more."
PIC_POWERED = "Powered by Swiggy"

# ---- opening Instamart to pay ------------------------------------------------------------------------------------------------
OPEN_INSTAMART_BTN = "Open Instamart"
OPEN_INSTAMART_BODY = "Your cart is ready in Swiggy. Open Instamart and sign in with the same Swiggy account to check it and pay.\nPowered by Swiggy"
OPEN_INSTAMART_BODY_CAP = "Open Instamart and sign in with the same Swiggy account to check your cart and pay.\nPowered by Swiggy"
