# Architecture
```
Browser -> Genie (app/genie.py) -> MCP /mcp (app/main.py) -> Commerce logic (app/core.py) -> SQLite
Claude / Cursor / Inspector -----> MCP /mcp
```
All run in one Python service. Commerce logic is a module rather than a separate network API.

## Safety is enforced in code
- **Diet and allergens:** filtered from search and menus, rejected at add to cart, checked again at preview and order.
- **Confirmation id:** stored server-side, tied to one user and one cart snapshot, expires in 5 minutes, single use.
- **Genie:** the model is not given `place_order`. Code places the order only when the next user message is a yes.
- **Over Rs 2000:** Genie asks twice. The server requires `high_value_confirmed`; an external MCP client could set it itself.
- **Prompt injection:** restaurant descriptions are never returned by any tool.
- **Auth:** passwords use salted PBKDF2; only token hashes are stored; every cart and order query is scoped to the user.
- **Budget:** carts over the profile budget are flagged, not blocked.

## Ask or act
The system prompt tells the model to ask one question when a request is vague, and otherwise to search and preview.
Ordering always needs a yes.

## An eval failure and the fix
Genie searched for "Jain" as a cuisine and found nothing. The first fix (a tool description saying not to)
made it believe it could not serve Jain requests. A second instruction, that results already satisfy the profile,
made the three Jain and gluten-free intents pass.

## Data model
| Table | Columns |
|---|---|
| users | id, email, password hash, profile (JSON) |
| tokens | token hash, user_id |
| carts | user_id, dish_id, qty |
| confirmations | id, user_id, cart snapshot, expires, used |
| orders | id, user_id, snapshot, placed time, cancelled |

Restaurants and dishes are loaded from `data/*.json` into memory.

## Trade-offs
| Choice | Gain | Cost |
|---|---|---|
| SQLite | No database account | Data lost on restart |
| One service | One deploy | Commerce logic is not a separate API |
| Plain HTML page | Small and quick | No streaming |
| Order status from elapsed time | No background worker | Simple simulation only |
