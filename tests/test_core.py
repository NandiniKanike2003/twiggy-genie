import os
os.environ["DB_PATH"] = ":memory:"
import pytest
from app import core

core.now = lambda: 1798180200.0  # 12:00 IST

def user(**p):
    return core.user_for(core.signup(f"{os.urandom(6).hex()}@t.in", "password123",
                                     {"city": "Pune", "diet": "veg", "allergens": [], **p}))

def a_dish(u, price=0):
    return next(d for d in core.D.values() if core.R[d["restaurant_id"]]["city"] == u["city"]
                and core.is_open(core.R[d["restaurant_id"]]) and not core.violation(u, d) and d["price"] > price)

def test_allergen_and_diet_blocked():
    u = user(allergens=["dairy"])
    for bad in (next(d for d in core.D.values() if "dairy" in d["allergens"]),
                next(d for d in core.D.values() if d["veg_type"] == "nonveg")):
        with pytest.raises(core.Refused):
            core.add_to_cart(u, bad["id"])

def test_confirmation_rules():
    u, other = user(), user()
    d = a_dish(u)
    core.add_to_cart(u, d["id"])
    cid = core.preview_order(u)["confirmation_id"]
    for who, c in ((u, "made-up"), (other, cid)):
        with pytest.raises(core.Refused):
            core.place_order(who, c)
    core.add_to_cart(u, d["id"], 2)
    with pytest.raises(core.Refused):
        core.place_order(u, cid)
    cid = core.preview_order(u)["confirmation_id"]
    assert core.place_order(u, cid)["status"] == "PLACED"
    with pytest.raises(core.Refused):
        core.place_order(u, cid)

def test_high_value():
    u = user()
    core.add_to_cart(u, a_dish(u, 100)["id"], 30)
    cid = core.preview_order(u)["confirmation_id"]
    with pytest.raises(core.Refused):
        core.place_order(u, cid)
    assert core.place_order(u, cid, True)["total"] > 2000
