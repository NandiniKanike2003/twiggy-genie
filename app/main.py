import secrets
from typing_extensions import TypedDict
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.routing import Route
from app import core

class Dish(TypedDict):
    dish_id: str; name: str; price: int; spice_level: int; allergens: list[str]; rating: float; eta_minutes: int
class Restaurant(TypedDict):
    restaurant_id: str; name: str; cuisine: str; rating: float; dishes: list[Dish]
class Menu(TypedDict):
    restaurant_id: str; name: str; open: bool; dishes: list[Dish]
class Item(TypedDict):
    dish_id: str; name: str; qty: int; price: int
class Cart(TypedDict):
    restaurant_id: str | None; items: list[Item]; total: int; over_budget: bool
class Preview(Cart):
    address: str; eta_minutes: int; confirmation_id: str; needs_high_value_confirmation: bool
class Order(TypedDict):
    order_id: str; status: str; total: int

mcp = FastMCP("twiggy", stateless_http=True, json_response=True,
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

def me(ctx: Context):
    return core.user_for(ctx.request_context.request.headers.get("authorization", "")[7:])

@mcp.tool()
def search_restaurants(ctx: Context, query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
                       max_price: int | None = None, min_rating: float = 0, max_eta: int | None = None,
                       min_spice: int = 1) -> list[Restaurant]:
    """Search open restaurants and dishes. The user's diet and allergens are ALREADY applied, so every result is safe:
    never search for 'jain' or 'gluten free' as a cuisine. query matches dish names. cuisine is one of: South Indian,
    North Indian, Chinese, Street Food, Healthy, Seafood, Biryani, Desserts."""
    known = sorted({r["cuisine"] for r in core.R.values()})
    if cuisine:  # accept 'Dessert'; drop values that are not cuisines, such as 'Jain'
        cuisine = next((c for c in known if cuisine.lower().rstrip("s") in c.lower()), None)
    return core.search(me(ctx), query, cuisine, veg_only, max_price, min_rating, max_eta, min_spice)

@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> Menu:
    """Menu filtered to the user's diet and allergens."""
    return core.menu(me(ctx), restaurant_id)

@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, qty: int = 1) -> Cart:
    """Set a dish's quantity in the cart (0 removes it)."""
    return core.add_to_cart(me(ctx), dish_id, qty)

@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Show the cart."""
    return core.cart(me(ctx))

@mcp.tool()
def preview_order(ctx: Context) -> Preview:
    """Preview the order. Show it to the user and wait for an explicit yes before place_order."""
    return core.preview_order(me(ctx))

@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, high_value_confirmed: bool = False) -> Order:
    """Place the previewed order only after the user says yes. Above Rs 2000, ask a second time."""
    return core.place_order(me(ctx), confirmation_id, high_value_confirmed)

@mcp.tool()
def track_order(ctx: Context, order_id: str) -> Order:
    """Order status."""
    return core.track_order(me(ctx), order_id)

@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> Order:
    """Cancel an order that is not yet being prepared."""
    return core.cancel_order(me(ctx), order_id)

def endpoint(fn):
    async def handler(request):
        try:
            return JSONResponse({"token": fn(await request.json())})
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return JSONResponse({"error": str(e)}, 400)
    return handler

try:  # demo login, recreated on every restart because free hosting wipes SQLite
    core.signup("demo@twiggy.test", "demo-pass-123", {"city": "Hyderabad", "diet": "veg", "allergens": ["peanut"], "budget": 500})
except core.Refused:
    pass

inner = mcp.streamable_http_app()
for path, fn in [
    ("/api/eval/token", lambda b: core.signup(f"eval-{secrets.token_hex(8)}@test.local", secrets.token_urlsafe(16), b)),
    ("/api/signup", lambda b: core.signup(b["email"], b["password"], b["profile"])),
    ("/api/login", lambda b: core.login(b["email"], b["password"]))]:
    inner.router.routes.append(Route(path, endpoint(fn), methods=["POST"]))

async def app(scope, receive, send):
    if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
        auth = dict(scope["headers"]).get(b"authorization", b"").decode()
        if not (auth.startswith("Bearer ") and core.user_for(auth[7:])):
            return await JSONResponse({"error": "unauthorized"}, 401)(scope, receive, send)
    await inner(scope, receive, send)
