# eBay → Discord Graded Pokémon Card Alerts

A Discord-based application that uses eBay's API and search filters to relay newly listed graded Pokémon cards that match your set parameters.

You create watches with slash commands inside Discord. The bot then checks eBay on a schedule and posts an alert when:

- a listing it **hasn't seen before** matches your search, and
- it passes **every filter you set**, such as grader, grade, set, price, seller or listing type.

Each alert shows the title, price, condition, seller and photo, and links to the listing:

```text
🆕 New Listing - PSA 10 Charizard
Pokemon Base Set Charizard 4/102 Holo PSA 10

💰 Price          📍 Condition      🏪 Seller
$1,250.00 USD     Graded            example_seller
```

*(Example only, not a real listing.)*

**Buy It Now only by default.** eBay leaves auctions out unless a watch asks for them. See [Include auctions](#include-auctions).

**Graded cards only if you say so.** Add a grader or grade filter to every watch that should skip raw cards.

**eBay US only.** The marketplace is set in the code.

> ⚠️ **Before first use:** `/create_task` and `/list_tasks` each need a one-line fix. See [step 4](#4-apply-two-fixes).

## Setup

You need Python 3.10 or newer, a Discord account and an eBay developer account.

### 1. Create the Discord bot

1. Create an application in the [Discord Developer Portal](https://discord.com/developers/applications), add a bot, and copy its token.
2. Turn on all three **Privileged Gateway Intents**, because the code requests every intent.
3. Invite it with the `bot` and `applications.commands` scopes. Allow it to View Channels, Send Messages and Embed Links.

### 2. Get eBay keys

1. Register at [eBay Developers](https://developer.ebay.com/) and create a **Production** keyset. The bot can't use Sandbox keys, which contain `SBX`.
2. If eBay shows the keyset as disabled, look for its marketplace account deletion notice. You have to subscribe or request an exemption before the keys work.

### 3. Install and configure

In `requirements.txt`, change the first line to `interactions.py>=5.10.0,<6`, then run:

```bash
pip install -r requirements.txt
```

Create a file named `.env` next to `main.py`:

```env
NEW_DISCORD_BOT_TOKEN=your_discord_bot_token
EBAY_APP_ID=your_production_app_id
EBAY_CLIENT_SECRET=your_production_client_secret
```

eBay may label the client secret "Cert ID".

### 4. Apply two fixes

Both are in `main.py`:

| Command | Problem | Change |
|---|---|---|
| `/create_task` | Submitting the form does nothing | `on_modal_response` → `on_modal_completion` |
| `/list_tasks` | Fails when there are active tasks | `BrandColors.BLUE` → `BrandColors.BLURPLE` |

### 5. Run

```bash
python test_ebay_connection.py   # check your eBay keys first
python main.py                   # start the bot
```

In Discord, run `/test`, then `/test_search query:pokemon charizard`.

The bot only watches while `main.py` is running, so use a computer or server that stays on.

## Commands

| Command | What it does |
|---|---|
| `/create_task` | Creates a watch that posts in the current channel |
| `/list_tasks` | Lists active watches |
| `/remove_task` | Stops a watch |
| `/test_search` | Runs one search and shows up to 3 results |
| `/pokemon_help` | Shows filter help (some examples there are outdated) |
| `/test` | Confirms the bot is responding |

## Adding a watch

Run `/create_task` with:

- **`name`**: the label on each alert. Don't use underscores.
- **`search_query`**: what you'd type into eBay, such as `pokemon charizard`.
- **`seller_username`** (optional): watch one seller. If the username has an underscore, use the `sellers` filter instead.
- **`interval_minutes`** (optional): time between checks. The default is 5.

Keep the name, search and seller under about 80 characters combined, or Discord may reject the form.

A form then opens with three optional boxes: **Category ID**, **Aspect Filters** and **Field Filters**. For cards, use category `183454`.

### Example watches

**PSA 10 Base Set Charizard**

- Search: `pokemon charizard`
- Aspect filters:

  ```json
  {"Professional Grader": "{PSA}", "Grade": "{10}", "Set": "{Base Set}"}
  ```

**High-grade Umbreon from several graders, $100 to $500**

- Search: `pokemon umbreon`
- Aspect filters:

  ```json
  {"Professional Grader": "{PSA|BGS|CGC}", "Grade": "{10|9.5}"}
  ```

- Field filters:

  ```json
  {"price": "[100..500]", "priceCurrency": "USD"}
  ```

**Graded Japanese Lugia, auctions included**

- Search: `pokemon lugia`
- Aspect filters:

  ```json
  {"Professional Grader": "{PSA|BGS|CGC|SGC}", "Language": "{Japanese}"}
  ```

- Field filters:

  ```json
  {"buyingOptions": "{FIXED_PRICE|AUCTION}"}
  ```

If a watch finds nothing, check that eBay currently uses those names and values, as described below.

### Aspect filters: the card

These use the item details sellers fill in: grader, grade, set, character, language, rarity and so on.

- Put every value in **curly braces**, and separate alternatives with `|`.
- Names and values must match eBay's exactly.
- Always enter the category ID too.

To list the current names and values:

```bash
python discover_working_aspects.py
```

### Field filters: the listing

- **`price`** and **`priceCurrency`**: always use them together. `[100..500]` is a range, `[..500]` is a maximum, and `[100]` is a minimum.
- **`buyingOptions`**: `{FIXED_PRICE}`, `{AUCTION}`, `{BEST_OFFER}`, or a mix.
- **`sellers`** / **`excludeSellers`**: `{seller_one|seller_two}`. Leave `seller_username` blank if you use `sellers`.
- **`itemLocationCountry`**: a two-letter code, such as `US` or `JP`.
- **`maxDeliveryCost`**: `0` for free shipping. No other value works.
- **`returnsAccepted`**: `true` for sellers who take returns.
- **`itemStartDate`**: `[2026-12-31T00:00:00Z]` for listings that went live after that time, in UTC.

### Include auctions

Add this to the watch's field filters. Without it, you only get Buy It Now listings.

```json
{"buyingOptions": "{FIXED_PRICE|AUCTION}"}
```

## How it works

1. Each watch is saved to `ebay_tasks.db` and runs on its own timer.
2. Each check asks eBay for up to 20 matches.
3. Matches the watch hasn't seen are posted, up to 5 per check.
4. eBay access is renewed automatically. If it expires, one check may post an error before the next one recovers.

### First run

A new watch hasn't seen anything yet, so its first check **posts up to 5 existing listings**. The rest of that first batch is marked as seen without being posted. To avoid most of this, set `itemStartDate` to the current time in UTC.

### How "graded" is decided

The bot doesn't read titles or photos. It relies on eBay's item details, so a slab whose seller left the grader blank won't match a grader filter. Adding `psa 10` to the search text instead can catch some of those, but may also bring in raw cards described as "PSA 10 worthy."

### Choosing an interval

eBay limits how many searches you can run each day. A 5-minute watch uses about 288 a day, and a 1-minute watch uses about 1,440. eBay's usual default is 5,000 a day, but check your own limit in your developer account.

## Files

| File | Purpose |
|---|---|
| `main.py` | The bot |
| `test_ebay_connection.py` | Checks your eBay keys |
| `test_simple_search.py` | Tests searches using the bot's own code |
| `discover_working_aspects.py` | Lists current aspect names and values |
| `discover_aspects.py` | Older discovery script that makes many more requests |
| `test_aspect_filters.py` | Tries a fixed list of aspect filters |
| `verified_pokemon_aspects.py`, `working_pokemon_aspects.py` | Hand-written value lists. The bot doesn't use them |
| `ebay_tasks.db` | Saved watches, created automatically |
| `setup_guide.md`, `filter_reference.md` | Older guides. If they disagree with this README, follow this one |

## Known issues

- **Older listings can appear as new.** The bot doesn't sort by newest or check listing dates. Setting `itemStartDate` limits how far back they go.
- **Busy watches can miss listings.** When more than 5 new matches arrive in one check, the extras are marked as seen but never posted. Narrower filters help.
- **Watches stop when the bot restarts.** They stay in the database but don't resume, so create them again.
- **Anyone can manage watches.** The code has no permission checks. Limit the commands under Server Settings → Integrations.

### What it doesn't do

It has no price-drop alerts, market price comparison or @mentions, and it never bids or buys.

## Troubleshooting

| Problem | Try this |
|---|---|
| "eBay API is not configured" | Check `EBAY_APP_ID` in `.env`, then restart |
| "Failed to get access token" | Check both eBay values, and that they're Production keys |
| "Authentication failed" more than once | Check your eBay keys |
| Error 429 | You've hit a limit. Use longer intervals or fewer watches |
| No results | Remove filters and add them back one at a time. Check braces and `priceCurrency` |
| No auctions | See [Include auctions](#include-auctions) |
| A watch never posts | Check that the bot can view and post in that channel |

## Keep your keys private

Never share or commit `.env`, and reset any key that leaks. If you use Git, add this to `.gitignore`:

```gitignore
.env
*.db
__pycache__/
discovered_*.json
```
