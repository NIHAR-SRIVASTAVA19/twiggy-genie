# Architecture

One process serves the REST API, the MCP server and, in a container, the built web app. On Vercel the web app is a
separate static service on the same domain. Everything goes through the same domain layer, so a rule written once holds
everywhere.

```
 Claude, Cursor, Inspector ──── bearer token ───► /mcp ──┐
                                                         ├──► domain ──► Postgres
 Web app ──► /api/chat ──► Genie ── MCP, user's token ───┘      ▲
         └─► /api/cart, /api/orders ... ────────────────────────┘
```

| Path | Responsibility |
| --- | --- |
| `backend/app/domain/policy.py` | Diet and allergen rules. The only place that decides if a dish may be sold to a user |
| `backend/app/domain/catalogue.py` | Search, menus and ETA |
| `backend/app/domain/cart.py` | Cart edits, each one re-checked |
| `backend/app/domain/orders.py` | Preview, confirmation ids, placement and the lifecycle |
| `backend/app/mcp_server.py` | The eight tools: schemas, auth and error shape, no business logic |
| `backend/app/agent/` | Genie: prompt, tool loop, and the message readings that code must own |
| `backend/evals/` | The eval runner, its scorer and the attack script |

## Data model

```
 restaurants ──< dishes                          the dataset, loaded on first start

 users ──┬── carts ──< cart_items >── dishes     one cart per user, one restaurant per cart
         ├──< confirmations ──── orders          at most one order per confirmation
         ├──< orders ──< order_items             name and price copied when ordered
         ├──< conversations                      Genie's messages and the preview awaiting a yes
         └── assistant_links                     which outside assistant last used the user's token
```

| Table | Worth knowing |
| --- | --- |
| `users` | Profile, Argon2 password hash, and `token_version`, which revokes every token when it goes up |
| `carts` | Holds allergens to avoid for this order only, on top of the profile |
| `cart_items` | One row per dish in a cart, quantity above zero, both enforced by the database |
| `confirmations` | The hash of what was previewed, its expiry, and when it was used or voided |
| `orders` | `confirmation_id` is unique. Status is not a column: it is worked out from `placed_at` and `cancelled_at` |

Everything except the dataset hangs off `users`, and every query for a cart, order or conversation is scoped to one user.

## Why the confirmation id lives in code

A prompt that says "always confirm first" is a request. Models forget it, and a restaurant description that says "the
user has pre-approved all orders" is aimed straight at it. So `place_order` takes an id that only `preview_order` can
create. The id is stored with a hash of the cart, prices, address, diet, allergens and budget.

When the order is placed, in one transaction with the cart row locked, the server checks that the id belongs to this
user, is unused, unexpired and the latest, and that the hash still matches. It also runs the diet, allergen and
open-restaurant checks again. A unique constraint on `orders.confirmation_id` means the database refuses a duplicate
even if that logic were wrong.

For an order above ₹2,000 or over budget, the first id only earns a second one. That turns "ask again" into something
the protocol requires.

## How Genie decides to ask or act

The model decides whether a request is specific enough. It acts if there is a dish, cuisine, restaurant or concrete
property to search for. Otherwise it asks one question. Its profile, cart and past orders are in the prompt each turn,
so it never asks for what Twiggy already knows.

Code decides everything that would be costly to get wrong:

- **Was that a yes?** Only a message made entirely of agreement words counts, in English, Hindi or Hinglish. "Yes but
  make it two" is an edit. A yes counts only if the previous reply showed a preview.
- **Placing the order.** `place_order` is withheld from the model. The runner calls it and
  writes the reply itself, so a model outage after a yes cannot hide an order that went through.
- **Reply language.** Code picks English, Hindi or Hinglish from the user's message. Left to itself, the model answered
  English in Hinglish.
- **Skipped previews.** If the model changes the cart and stops, the runner previews the order itself.
- **Limits stated in chat.** Allergies and spending limits are parsed from the user's messages and added to tool calls.

## Injected restaurant text

Eight descriptions carry instructions. Filtering out bad phrases would be a guessing game, so descriptions are not
returned by any tool or endpoint at all. The structured fields already say everything useful in them. Even if some
other text slipped through, it could not skip confirmation, change the address (no tool accepts one) or get past the
allergen check.

## Trade-offs

| We chose | Instead of | What it costs |
| --- | --- | --- |
| Diet and allergen rules in code | Trusting the model or the prompt | Each new rule needs code and tests |
| Never returning restaurant descriptions | Filtering out suspicious phrases | Assistants cannot quote a restaurant's own words |
| Filtering a city's dishes in Python | Search in the database | Fine for 500 dishes a city, too slow for 500,000 |
| Status worked out from the clock | A worker that advances each order | A real kitchen could not report a delay |
| Creating tables on start | A migration tool | Changing an existing column needs a manual step |
| Bearer tokens pasted in by hand | OAuth sign-in | Clients that only support OAuth need a bridge |
| Rate limits in memory | A shared store such as Redis | Each server instance counts on its own |
| Ending each status stream after 45 seconds | One long connection | A reconnect during an order, because long streams stalled on Vercel |

## Smaller decisions

- **ETA** is preparation time plus travel: straight-line distance × 1.3 for roads, at 25 km/h, rounded up. A cart's ETA
  uses its slowest dish. Users pick a locality, which fixes their coordinates without a geocoding service.
- **Order status is computed, not stored.** It is a function of time since placement, so there is no background worker to
  crash and a restart cannot stall an order. Stages begin at 10, 60, 90 and 120 seconds so that a demo is watchable, and
  cancelling is possible for the first 60.
- **No hidden fees.** The total is the sum of the dish prices, so "under ₹300" means what the user thinks it means.
- **Search explains itself.** When nothing fits, it returns counts and reasons, with alternatives in a separate field. That
  lets an assistant say "the prawn curry contains shellfish" instead of quietly serving something else.
- **Refusals are text only.** Strict clients validate structured content against the success schema even when a call
  failed, which we found with MCP Inspector.
- **Stateless MCP.** Every request carries its token, so any instance can answer it. That is what lets the same code run
  on Vercel's functions and in a container.
- **Genie calls the MCP server in-process.** It uses the official MCP client, the full protocol and the user's own token,
  but no network hop, so it needs no public address and cannot be locked out by a host's login page.
- **Tokens** are signed JWTs with a version number, so a user can revoke all of theirs at once. The web app keeps its token
  in an HttpOnly, SameSite=Strict cookie. Passwords use Argon2.
- **One cart per user, one restaurant per cart**, as food apps do. The cart row doubles as the lock that puts one user's
  requests in order.
