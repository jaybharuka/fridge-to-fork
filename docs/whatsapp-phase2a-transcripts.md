# Phase 2a sample conversations (fakes only)

### 1. First message and help

YOU: hi
BOT: I'm Fridge to Fork. Send a photo of your fridge (up to 3) and I'll tell you what you can cook. Or send a dish name and I'll give you the recipe.

You can also say: menu, saved, preferences, my orders, start over, cancel or stop.

### 2. Photo to dishes to recipe

YOU: [photo of fridge]
BOT: Got photo 1 of 3. Scan now, or add another?
     [Scan now] [Add photo]
YOU: taps [Scan now]
BOT: Looking at your fridge. This usually takes 30 to 60 seconds.
BOT: So far I see: egg, tomato.
BOT: Here is what I found in your fridge:
egg, tomato

An AI reads the photo, so check the list.

Pick a dish to see the recipe.
     list (Choose a dish): Egg curry - Indian, 20 min, 2 missing
YOU: picks "Egg curry"
BOT: *Egg curry*
For 2 people, about 20 min.

You have: egg (2)
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]

### 3. Dish name to recipe

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]

### 4. Preferences and budget

YOU: preferences
BOT: Your preferences:
Diet: No preference
Spice: No preference
Servings: 2
Budget: No preference

What would you like to change?
     [Diet] [Spice] [Servings]
YOU: taps [Diet]
BOT: Which diet should I follow?
     list (Diet): Vegetarian | Jain | Eggless | No preference
YOU: budget 300
BOT: Budget set to ₹300. I'll tell you if a cart goes over it.
YOU: servings 3
BOT: Done. Servings is now 3.
BOT: Your preferences:
Diet: No preference
Spice: No preference
Servings: 3
Budget: ₹300

What would you like to change?
     [Diet] [Spice] [Servings]
YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 3 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]

### 5. Save and reopen a recipe

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]
YOU: taps [Save recipe]
BOT: Saved. Say saved to find it again.
BOT: What next?
     [Order missing] [Start over]
YOU: saved
BOT: Your saved recipes. Pick one to open it.
     list (Saved recipes): Egg curry - 4 ingredients, for 2 people
YOU: picks "Egg curry"
BOT: *Egg curry*
For 2 people.

Ingredients: egg (2), onion (1), tomato (1)

How to make it:
1. Beat the eggs.
2. Cook it.
BOT: What next?
     [Order these] [Delete] [Back]

### 6. Swiggy login with code echo (order tapped while logged out)

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]
YOU: taps [Order missing]
BOT: To order, connect your Swiggy account. Tap the button and log in to Swiggy. It will show you a 6-digit code: type that code here to finish. The link works once and expires in 10 minutes.
     link button: Connect Swiggy
(you tap the link, log in to Swiggy; the web page shows a 6-digit code, e.g. 482915)
YOU: 000000
BOT: That code isn't right. 4 tries left.   [wording from copy.CODE_WRONG; full flow tested in tests/test_wa_login.py]
YOU: 482915
BOT: Connected to Swiggy. It lasts about 5 days. Say logout to disconnect any time.   [then the order continues at the address step]

### 7. Address pick, items, cart review, change, removal, budget, offer

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]
YOU: taps [Order missing]
BOT: Where should it be delivered?
     list (Choose address): Home | Work
YOU: picks "Work"
BOT: For Egg curry, at Work:
1. Fresh Onion (1 kg) x1: ₹40
2. Tomato Hybrid (1 kg) x1: ₹60
Items: about ₹100. Delivery and fees come after the cart is built.
To edit: change 2, remove 2 or qty 2 3.

Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.
     [Build cart] [Cancel]
YOU: qty 2 2
BOT: For Egg curry, at Work:
1. Fresh Onion (1 kg) x1: ₹40
2. Tomato Hybrid (1 kg) x2: ₹120
Items: about ₹160. Delivery and fees come after the cart is built.
To edit: change 2, remove 2 or qty 2 3.

Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.
     [Build cart] [Cancel]
YOU: change 2
BOT: Options for tomato. Pick one.
     list (Options): Tomato Desi - 500 g ₹45
YOU: picks "Tomato Desi"
BOT: For Egg curry, at Work:
1. Fresh Onion (1 kg) x1: ₹40
2. Tomato Desi (500 g) x2: ₹90
Items: about ₹130. Delivery and fees come after the cart is built.
To edit: change 2, remove 2 or qty 2 3.

Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.
     [Build cart] [Cancel]
YOU: taps [Build cart]
BOT: Your cart at Work:
1. Fresh Onion (1 kg) x1: ₹40
2. Tomato Desi (500 g) x2: ₹90
Item total: ₹130
Delivery fee: ₹15
To pay: ₹145
That's ₹45 over your ₹100 budget.
To edit: change 2, remove 2 or qty 2 3.
BOT: Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.

What next?
     list (What next): See offers | Cheaper options | Open the app | Done
YOU: qty 1 5
BOT: Your cart at Work:
1. Fresh Onion (1 kg) x5: ₹200
2. Tomato Desi (500 g) x2: ₹90
Item total: ₹290
Delivery fee: ₹15
To pay: ₹305
That's ₹205 over your ₹100 budget.
To edit: change 2, remove 2 or qty 2 3.
BOT: Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.

What next?
     list (What next): See offers | Cheaper options | Open the app | Done
YOU: picks "Cheaper options"
BOT: These cheaper options would bring it down. Pick one to swap.
     list (Cheaper options): Onion Premium - saves about ₹50, 500 g
YOU: picks "Onion Premium"
BOT: Swapped.
BOT: Your cart at Work:
1. Onion Premium (500 g) x5: ₹150
2. Tomato Desi (500 g) x2: ₹90
Item total: ₹240
Delivery fee: ₹15
To pay: ₹255
That's ₹155 over your ₹100 budget.
To edit: change 2, remove 2 or qty 2 3.
BOT: Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.

What next?
     [See offers] [Open the app] [Done]
YOU: remove 2
BOT: Your cart at Work:
1. Onion Premium (500 g) x5: ₹150
Item total: ₹150
Delivery fee: ₹15
To pay: ₹165
That's ₹65 over your ₹100 budget.
To edit: change 2, remove 2 or qty 2 3.
BOT: Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.

What next?
     [See offers] [Open the app] [Done]
YOU: taps [See offers]
BOT: Offers you can use on this cart. Pick one to apply it.
     list (Offers): Save 20 rupees - On orders above 99
YOU: picks "Save 20 rupees"
BOT: Applied Save 20 rupees. You save ₹20. New total: ₹145.
BOT: Your cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.

What next?
     [See offers] [Open the app] [Done]

### 8. Token expired mid flow

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]
YOU: taps [Order missing]
BOT: For Egg curry, at Home:
1. Fresh Onion (1 kg) x1: ₹40
2. Tomato Hybrid (1 kg) x1: ₹60
Items: about ₹100. Delivery and fees come after the cart is built.
To edit: change 2, remove 2 or qty 2 3.

Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.
     [Build cart] [Cancel]
YOU: taps [Build cart]
BOT: Your Swiggy login has expired (they last about 5 days). Tap the button to connect again, then type the 6-digit code it shows you here. The link works once and expires in 10 minutes.
     link button: Connect Swiggy

### 9. My orders

YOU: my orders
BOT: Your latest orders:
1. Onion, Tomato and 1 more: On the way, about 12 min left
2. Eggs: delivered
Status comes straight from Swiggy.

### 10. Delete my data

YOU: delete my data
BOT: This deletes everything I keep about you: your preferences, saved recipes and your Swiggy connection. It can't be undone. Delete it all?
     [Yes, delete all] [No, keep it]
YOU: taps [Yes, delete all]
BOT: Done. I've deleted your preferences, saved recipes and Swiggy connection. Message me any time to start fresh.
YOU: my orders
BOT: To order, connect your Swiggy account. Tap the button and log in to Swiggy. It will show you a 6-digit code: type that code here to finish. The link works once and expires in 10 minutes.
     link button: Connect Swiggy

### 11. Failures: Swiggy outage, nothing found, unsupported file, long text, emoji

YOU: Egg curry
BOT: Working out the recipe for Egg curry. This usually takes 30 to 60 seconds.
BOT: *Egg curry*
For 2 people, about 20 min.

You haven't scanned your fridge, so everything is listed as something you need.
You need: onion, tomato
Pantry basics assumed: salt.
What's missing costs about ₹20 (a rough estimate, not a Swiggy price).
BOT: How to make it:
1. Beat the eggs.
2. Cook it.

What next?
     [Order missing] [Save recipe] [Start over]
YOU: taps [Order missing]
BOT: Swiggy isn't answering right now, so I couldn't finish. Please try again in a few minutes.
YOU: 😀
BOT: Send a photo of your fridge, or a dish name.
YOU: [5000 characters of text]
BOT: That message is too long for me. Send a dish name, or a photo of your fridge.
