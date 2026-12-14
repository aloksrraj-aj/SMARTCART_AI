import re
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.category import Category
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.store import Store
from app.utils.google_product_sync import (
    discover_products_from_google,
    ensure_product_columns,
    sync_single_product_live,
)

router = APIRouter(
    prefix="/ai",
    tags=["AI Grocery Assistant"]
)


class AssistantRequest(BaseModel):
    prompt: str
    pincode: Optional[str] = None


class DiscoverRequest(BaseModel):
    query: str


class RefreshProductsRequest(BaseModel):
    product_ids: Optional[List[int]] = None
    batch_limit: Optional[int] = 6


NON_FOOD_WORDS = {
    "soap", "lifebuoy", "dove", "lux", "dettol", "cleaner", "lizol", "harpic",
    "detergent", "surf", "ariel", "tide", "shampoo", "conditioner", "toothpaste",
    "colgate", "brush", "handwash", "sanitizer", "phenyl", "floor", "dishwash", "vim"
}

HINDI_STOPWORDS = {
    "banana", "banani", "banane", "bana", "banao", "chahiye", "hai", "hain",
    "ka", "ke", "ki", "ko", "liye", "wala", "wali", "wale", "batao", "saman",
    "items", "item", "for", "with", "and", "the", "mujhe", "humko", "logo", "log",
    "price", "rate", "cost", "kya", "kitne", "kitna", "andar", "mein", "me", "under"
}

RECIPE_TEMPLATES = {
    "pakora": {
        "title": "Pakora & Chai Ingredients",
        "search_items": ["Fortune Besan 500 g", "Fresh Onion 1 kg", "Fortune Sunflower Oil 1 L", "Tata Salt 1 kg", "Everest Garam Masala 100 g", "Tata Tea Gold 500 g"],
        "default_servings": 4
    },
    "pakoda": {
        "title": "Pakoda & Chai Ingredients",
        "search_items": ["Fortune Besan 500 g", "Fresh Onion 1 kg", "Fortune Sunflower Oil 1 L", "Tata Salt 1 kg", "Everest Garam Masala 100 g", "Tata Tea Gold 500 g"],
        "default_servings": 4
    },
    "paneer": {
        "title": "Paneer Dish Ingredients",
        "search_items": ["Amul Fresh Paneer 200 g", "Amul Butter 500 g", "Fresh Tomato 1 kg", "Fresh Onion 1 kg", "MDH Kitchen King 100 g", "Aashirvaad Atta 5 kg"],
        "default_servings": 4
    },
    "breakfast": {
        "title": "Smart Breakfast Combo",
        "search_items": ["Amul Taaza Milk 500 ml", "Britannia Bread 400 g", "Amul Butter 500 g", "Tata Tea Gold 500 g", "Good Day Cookies 200 g"],
        "default_servings": 2
    },
    "nashta": {
        "title": "Morning Nashta Basket",
        "search_items": ["Amul Taaza Milk 500 ml", "Britannia Bread 400 g", "Amul Butter 500 g", "Red Label Tea 500 g", "Parle-G 800 g"],
        "default_servings": 2
    },
    "chai": {
        "title": "Evening Chai & Snacks Combo",
        "search_items": ["Tata Tea Gold 500 g", "Amul Taaza Milk 500 ml", "Britannia Marie Gold 250 g", "Good Day Cookies 200 g"],
        "default_servings": 2
    },
    "dal": {
        "title": "Dal Chawal / Ghar Ka Khana",
        "search_items": ["Tata Sampann Toor Dal 1 kg", "India Gate Basmati Rice 5 kg", "Amul Pure Ghee 500 ml", "Tata Salt 1 kg", "Everest Garam Masala 100 g"],
        "default_servings": 4
    },
    "biryani": {
        "title": "Veg / Paneer Biryani Ingredients",
        "search_items": ["India Gate Basmati Rice 5 kg", "Amul Fresh Paneer 200 g", "Amul Masti Dahi 400 g", "Amul Pure Ghee 500 ml", "Everest Garam Masala 100 g"],
        "default_servings": 4
    },
    "poha": {
        "title": "Morning Poha Ingredients",
        "search_items": ["Rajdhani Poha 500 g", "Fresh Onion 1 kg", "Fortune Sunflower Oil 1 L", "Tata Salt 1 kg", "Tata Tea Gold 500 g"],
        "default_servings": 2
    },
    "paratha": {
        "title": "Aloo / Paneer Paratha Ingredients",
        "search_items": ["Aashirvaad Atta 5 kg", "Amul Fresh Paneer 200 g", "Fresh Potato 1 kg", "Amul Butter 500 g", "Amul Masti Dahi 400 g"],
        "default_servings": 4
    }
}


def is_food_item(name: str, brand: str = "") -> bool:
    text = f"{name} {brand}".lower()
    return not any(word in text for word in NON_FOOD_WORDS)


def extract_budget(text: str) -> Optional[float]:
    patterns = [
        r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)",
        r"(\d+(?:\.\d+)?)\s*(?:₹|rs\.?|rupees|rupaye|rupaya|mein|me|ke andar|under|below|budget)",
        r"(?:under|below|within|budget|max)\s*(?:₹|rs\.?)?\s*(\d+(?:\.\d+)?)"
    ]
    for pat in patterns:
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            val = float(match.group(1))
            if val >= 20:
                return val
    return None


def extract_servings(text: str) -> int:
    match = re.search(r"(\d+)\s*(?:logo|log|logon|people|person|persons|serving|servings|members)", text, re.IGNORECASE)
    if match:
        count = int(match.group(1))
        return max(1, min(count, 20))
    return 2


@router.post("/refresh-products-live")
def refresh_products_live(payload: RefreshProductsRequest, db: Session = Depends(get_db)):
    """Syncs specific cart products or a batch of unsynced catalog products with actual Google prices & photos."""
    ensure_product_columns(db)
    synced_count = 0

    if payload.product_ids:
        products = db.query(Product).filter(Product.id.in_(payload.product_ids)).all()
        for p in products:
            if not p.live_synced or not p.image:
                sync_single_product_live(db, p, force=False)
                synced_count += 1
    else:
        limit = max(1, min(payload.batch_limit or 6, 12))
        unsynced = (
            db.query(Product)
            .filter((Product.live_synced == False) | (Product.live_synced == None))
            .order_by(Product.id)
            .limit(limit)
            .all()
        )
        for p in unsynced:
            sync_single_product_live(db, p, force=False)
            synced_count += 1

    return {"status": "ok", "synced_count": synced_count}


@router.post("/discover-products")
def discover_and_save_products(payload: DiscoverRequest, db: Session = Depends(get_db)):
    q = (payload.query or "").strip()
    if not q:
        return []

    saved_products = discover_products_from_google(db, q)
    return [
        {
            "id": prod.id,
            "name": prod.name,
            "brand": prod.brand,
            "image": prod.image,
            "unit": prod.unit,
            "category_id": prod.category_id,
            "description": prod.description,
            "shelf_life": prod.shelf_life
        }
        for prod in saved_products
    ]


def build_product_payload(db: Session, product: Product, categories: dict, store_map: dict, quantity: int = 1, reason: str = "") -> Optional[dict]:
    p_prices = db.query(ProductPrice).filter(ProductPrice.product_id == product.id).all()
    valid_prices = [float(pp.price) for pp in p_prices if pp.price is not None]
    if not valid_prices:
        return None
    min_p = min(valid_prices)
    store_breakdown = [
        {
            "store_id": pp.store_id,
            "store_name": store_map.get(pp.store_id, f"Store {pp.store_id}"),
            "price": float(pp.price)
        }
        for pp in p_prices
        if pp.price is not None
    ]
    return {
        "id": product.id,
        "name": product.name,
        "brand": product.brand,
        "image": product.image,
        "unit": product.unit,
        "category_id": product.category_id,
        "category": categories.get(product.category_id, "Groceries"),
        "min_price": min_p,
        "quantity": quantity,
        "reason": reason,
        "store_prices": store_breakdown
    }


@router.post("/assistant")
def smart_grocery_assistant(payload: AssistantRequest, db: Session = Depends(get_db)):
    ensure_product_columns(db)
    prompt_raw = (payload.prompt or "").strip()
    if not prompt_raw:
        return {
            "title": "SmartCart AI Assistant",
            "summary": "Kuch type karein — jaise 'Pakora banana h', '4 logo ke liye paneer banana hai', ya '₹500 ke andar breakfast'.",
            "items": [],
            "store_comparison": [],
            "cheapest_store": None,
            "budget": None,
            "total_estimated": 0
        }

    prompt_lower = prompt_raw.lower()
    budget = extract_budget(prompt_lower)
    servings = extract_servings(prompt_lower)

    categories = {c.id: c.name for c in db.query(Category).all()}
    store_map = {s.id: s.name for s in db.query(Store).all()}

    matched_template = None
    for key, tpl in RECIPE_TEMPLATES.items():
        if key in prompt_lower:
            matched_template = tpl
            break

    candidate_queries = []
    title = "SmartCart AI Basket"

    if matched_template:
        title = f"{matched_template['title']} ({servings} Servings)"
        candidate_queries = matched_template["search_items"]
    else:
        words = [
            w for w in re.findall(r"[a-zA-Z]+", prompt_lower)
            if len(w) > 2 and w not in HINDI_STOPWORDS
        ]
        if words:
            candidate_queries = [" ".join(words)]
            title = f"Smart Basket: {' '.join(words).title()}"
        elif budget:
            title = f"Smart Breakfast & Essentials Under ₹{int(budget)}"
            candidate_queries = RECIPE_TEMPLATES["breakfast"]["search_items"]

    selected_entries = []
    running_total = 0.0

    for q_item in candidate_queries:
        q_core = re.sub(r"\b\d+\s*(?:g|gm|kg|ml|l|ltr)\b", "", q_item, flags=re.IGNORECASE).strip()
        prod = db.query(Product).filter(Product.name.ilike(f"%{q_core}%")).first()

        if not prod:
            discovered = discover_products_from_google(db, q_item)
            prod = discovered[0] if discovered else None
        elif not prod.live_synced:
            prod = sync_single_product_live(db, prod, force=False)

        if not prod or not is_food_item(prod.name, prod.brand):
            continue

        qty = 2 if (servings >= 4 and any(k in prod.name.lower() for k in ["paneer", "milk", "bread", "dahi", "besan"])) else 1
        built = build_product_payload(db, prod, categories, store_map, quantity=qty, reason="Google Live Price")
        if not built:
            continue

        if budget and (built["min_price"] * qty) > budget:
            qty = 1
            built["quantity"] = 1

        cost = built["min_price"] * qty
        if budget and (running_total + cost) > budget:
            continue

        running_total += cost
        selected_entries.append(built)

    budget_note = f" (₹{int(budget)} budget ke andar)" if budget else ""
    summary = f"Google se live prices aur actual product details fetch karke {len(selected_entries)} items select kiye gaye hain{budget_note}."

    store_totals = {}
    for item in selected_entries:
        qty = item["quantity"]
        for sp in item["store_prices"]:
            s_name = sp["store_name"]
            if s_name not in store_totals:
                store_totals[s_name] = {
                    "store_id": sp["store_id"],
                    "store_name": s_name,
                    "total_price": 0.0,
                    "matched_count": 0
                }
            store_totals[s_name]["total_price"] += sp["price"] * qty
            store_totals[s_name]["matched_count"] += 1

    total_items_needed = len(selected_entries)
    store_comparison = sorted(
        store_totals.values(),
        key=lambda x: (-x["matched_count"], x["total_price"])
    )

    for s in store_comparison:
        s["total_price"] = round(s["total_price"], 2)
        s["all_available"] = s["matched_count"] == total_items_needed

    cheapest_store = store_comparison[0] if store_comparison else None
    highest_price = max((s["total_price"] for s in store_comparison), default=0)
    savings = round(highest_price - cheapest_store["total_price"], 2) if cheapest_store and highest_price > cheapest_store["total_price"] else 0

    if cheapest_store:
        cheapest_store["savings"] = savings

    total_estimated = round(sum(i["min_price"] * i["quantity"] for i in selected_entries), 2)

    return {
        "title": title,
        "summary": summary,
        "budget": budget,
        "servings": servings,
        "total_estimated": total_estimated,
        "items": selected_entries,
        "store_comparison": store_comparison,
        "cheapest_store": cheapest_store
    }