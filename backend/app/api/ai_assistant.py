import json
import os
import re
import urllib.request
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
    is_valid_product_name,
    parse_json_block,
    sync_single_product_live,
    upsert_google_discovered_item,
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
    "colgate", "brush", "handwash", "sanitizer", "phenyl", "floor", "dishwash", "vim", "colin"
}

HOUSEHOLD_INTENT_WORDS = {
    "safai", "clean", "cleaning", "diwali", "home", "floor", "toilet", "bathroom",
    "bartan", "dishwash", "kapde", "laundry", "detergent", "wash", "hygiene", "household"
}

HINDI_STOPWORDS = {
    "banana", "banani", "banane", "bana", "banao", "chahiye", "hai", "hain",
    "ka", "ke", "ki", "ko", "liye", "wala", "wali", "wale", "batao", "saman",
    "items", "item", "for", "with", "and", "the", "mujhe", "humko", "logo", "log",
    "price", "rate", "cost", "kya", "kitne", "kitna", "andar", "mein", "me", "under", "karne"
}

INTENT_TEMPLATES = {
    "safai": {
        "title": "Home & Diwali Safai Essentials",
        "search_items": [
            {"name": "Lizol Floor Cleaner", "brand": "Lizol", "unit": "1 L", "category": "Groceries", "base_price": 199},
            {"name": "Harpic Toilet Cleaner", "brand": "Harpic", "unit": "1 L", "category": "Groceries", "base_price": 195},
            {"name": "Colin Glass Cleaner", "brand": "Colin", "unit": "500 ml", "category": "Groceries", "base_price": 99},
            {"name": "Vim Dishwash Liquid", "brand": "Vim", "unit": "750 ml", "category": "Groceries", "base_price": 155},
            {"name": "Surf Excel Detergent", "brand": "Surf Excel", "unit": "1 kg", "category": "Groceries", "base_price": 215},
            {"name": "Dettol Antiseptic Liquid", "brand": "Dettol", "unit": "500 ml", "category": "Groceries", "base_price": 189},
        ],
        "default_servings": 1
    },
    "cleaning": {
        "title": "Complete Home Cleaning Kit",
        "search_items": [
            {"name": "Lizol Floor Cleaner", "brand": "Lizol", "unit": "1 L", "category": "Groceries", "base_price": 199},
            {"name": "Harpic Toilet Cleaner", "brand": "Harpic", "unit": "1 L", "category": "Groceries", "base_price": 195},
            {"name": "Colin Glass Cleaner", "brand": "Colin", "unit": "500 ml", "category": "Groceries", "base_price": 99},
            {"name": "Vim Dishwash Liquid", "brand": "Vim", "unit": "750 ml", "category": "Groceries", "base_price": 155},
        ],
        "default_servings": 1
    },
    "diwali": {
        "title": "Diwali Safai & Home Care Basket",
        "search_items": [
            {"name": "Lizol Floor Cleaner", "brand": "Lizol", "unit": "1 L", "category": "Groceries", "base_price": 199},
            {"name": "Harpic Toilet Cleaner", "brand": "Harpic", "unit": "1 L", "category": "Groceries", "base_price": 195},
            {"name": "Colin Glass Cleaner", "brand": "Colin", "unit": "500 ml", "category": "Groceries", "base_price": 99},
            {"name": "Vim Dishwash Liquid", "brand": "Vim", "unit": "750 ml", "category": "Groceries", "base_price": 155},
            {"name": "Surf Excel Detergent", "brand": "Surf Excel", "unit": "1 kg", "category": "Groceries", "base_price": 215},
        ],
        "default_servings": 1
    },
    "pakora": {
        "title": "Pakora & Chai Ingredients",
        "search_items": [
            {"name": "Fortune Besan", "brand": "Fortune", "unit": "500 g", "category": "Groceries", "base_price": 58},
            {"name": "Fresh Onion", "brand": "Fresh", "unit": "1 kg", "category": "Groceries", "base_price": 36},
            {"name": "Fortune Sunflower Oil", "brand": "Fortune", "unit": "1 L", "category": "Groceries", "base_price": 135},
            {"name": "Tata Salt", "brand": "Tata", "unit": "1 kg", "category": "Groceries", "base_price": 28},
            {"name": "Everest Garam Masala", "brand": "Everest", "unit": "100 g", "category": "Groceries", "base_price": 86},
            {"name": "Tata Tea Gold", "brand": "Tata", "unit": "500 g", "category": "Beverages", "base_price": 265},
        ],
        "default_servings": 4
    },
    "pakoda": {
        "title": "Pakoda & Chai Ingredients",
        "search_items": [
            {"name": "Fortune Besan", "brand": "Fortune", "unit": "500 g", "category": "Groceries", "base_price": 58},
            {"name": "Fresh Onion", "brand": "Fresh", "unit": "1 kg", "category": "Groceries", "base_price": 36},
            {"name": "Fortune Sunflower Oil", "brand": "Fortune", "unit": "1 L", "category": "Groceries", "base_price": 135},
            {"name": "Tata Salt", "brand": "Tata", "unit": "1 kg", "category": "Groceries", "base_price": 28},
            {"name": "Everest Garam Masala", "brand": "Everest", "unit": "100 g", "category": "Groceries", "base_price": 86},
            {"name": "Tata Tea Gold", "brand": "Tata", "unit": "500 g", "category": "Beverages", "base_price": 265},
        ],
        "default_servings": 4
    },
    "paneer": {
        "title": "Paneer Dish Ingredients",
        "search_items": [
            {"name": "Amul Fresh Paneer", "brand": "Amul", "unit": "200 g", "category": "Dairy", "base_price": 92},
            {"name": "Amul Butter", "brand": "Amul", "unit": "500 g", "category": "Dairy", "base_price": 275},
            {"name": "Fresh Tomato", "brand": "Fresh", "unit": "1 kg", "category": "Groceries", "base_price": 40},
            {"name": "Fresh Onion", "brand": "Fresh", "unit": "1 kg", "category": "Groceries", "base_price": 36},
            {"name": "MDH Kitchen King", "brand": "MDH", "unit": "100 g", "category": "Groceries", "base_price": 84},
            {"name": "Aashirvaad Atta", "brand": "ITC", "unit": "5 kg", "category": "Groceries", "base_price": 235},
        ],
        "default_servings": 4
    },
    "breakfast": {
        "title": "Smart Breakfast Combo",
        "search_items": [
            {"name": "Amul Taaza Milk", "brand": "Amul", "unit": "500 ml", "category": "Dairy", "base_price": 28},
            {"name": "Britannia Bread", "brand": "Britannia", "unit": "400 g", "category": "Bakery", "base_price": 45},
            {"name": "Amul Butter", "brand": "Amul", "unit": "500 g", "category": "Dairy", "base_price": 275},
            {"name": "Tata Tea Gold", "brand": "Tata", "unit": "500 g", "category": "Beverages", "base_price": 265},
            {"name": "Good Day Cookies", "brand": "Britannia", "unit": "200 g", "category": "Snacks", "base_price": 45},
        ],
        "default_servings": 2
    },
    "nashta": {
        "title": "Morning Nashta Basket",
        "search_items": [
            {"name": "Amul Taaza Milk", "brand": "Amul", "unit": "500 ml", "category": "Dairy", "base_price": 28},
            {"name": "Britannia Bread", "brand": "Britannia", "unit": "400 g", "category": "Bakery", "base_price": 45},
            {"name": "Red Label Tea", "brand": "Brooke Bond", "unit": "500 g", "category": "Beverages", "base_price": 245},
            {"name": "Parle-G", "brand": "Parle", "unit": "800 g", "category": "Snacks", "base_price": 85},
        ],
        "default_servings": 2
    },
    "chai": {
        "title": "Evening Chai & Snacks Combo",
        "search_items": [
            {"name": "Tata Tea Gold", "brand": "Tata", "unit": "500 g", "category": "Beverages", "base_price": 265},
            {"name": "Amul Taaza Milk", "brand": "Amul", "unit": "500 ml", "category": "Dairy", "base_price": 28},
            {"name": "Britannia Marie Gold", "brand": "Britannia", "unit": "250 g", "category": "Snacks", "base_price": 40},
            {"name": "Good Day Cookies", "brand": "Britannia", "unit": "200 g", "category": "Snacks", "base_price": 45},
        ],
        "default_servings": 2
    },
    "dal": {
        "title": "Dal Chawal / Ghar Ka Khana",
        "search_items": [
            {"name": "Tata Sampann Toor Dal", "brand": "Tata Sampann", "unit": "1 kg", "category": "Groceries", "base_price": 168},
            {"name": "India Gate Basmati Rice", "brand": "India Gate", "unit": "5 kg", "category": "Groceries", "base_price": 540},
            {"name": "Amul Pure Ghee", "brand": "Amul", "unit": "500 ml", "category": "Dairy", "base_price": 315},
            {"name": "Tata Salt", "brand": "Tata", "unit": "1 kg", "category": "Groceries", "base_price": 28},
            {"name": "Everest Garam Masala", "brand": "Everest", "unit": "100 g", "category": "Groceries", "base_price": 86},
        ],
        "default_servings": 4
    },
    "biryani": {
        "title": "Veg / Paneer Biryani Ingredients",
        "search_items": [
            {"name": "India Gate Basmati Rice", "brand": "India Gate", "unit": "5 kg", "category": "Groceries", "base_price": 540},
            {"name": "Amul Fresh Paneer", "brand": "Amul", "unit": "200 g", "category": "Dairy", "base_price": 92},
            {"name": "Amul Masti Dahi", "brand": "Amul", "unit": "400 g", "category": "Dairy", "base_price": 35},
            {"name": "Amul Pure Ghee", "brand": "Amul", "unit": "500 ml", "category": "Dairy", "base_price": 315},
            {"name": "Everest Garam Masala", "brand": "Everest", "unit": "100 g", "category": "Groceries", "base_price": 86},
        ],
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


def plan_basket_with_gemini(prompt_raw: str) -> Optional[dict]:
    """Uses Gemini 2.5 Flash + Google Search Grounding to convert ANY Hindi/Hinglish/English query into real Indian products."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None

    system_prompt = (
        "You are SmartCart AI Grocery & Household Shopping Assistant for India.\n"
        f"User Request: '{prompt_raw}'\n"
        "Understand the user's intent (whether it is a recipe like pakora/paneer, home cleaning like Diwali safai, puja items, snacks, or a budget request).\n"
        "Use Google Search to select 4 to 6 REAL, specific Indian retail products (with real brand names like Lizol, Harpic, Surf Excel, Vim, Fortune, Amul, Tata, Britannia) and their ACTUAL current Indian prices in INR (₹).\n"
        "CRITICAL RULES:\n"
        "- NEVER use the user's sentence or Hindi verbs (like 'Diwali Safai Karne') as a product name.\n"
        "- If the user asks for food/recipes, ONLY return edible ingredients.\n"
        "- If the user asks for cleaning/safai/household items, ONLY return cleaning/household products.\n"
        "- Strictly respect any budget mentioned by the user.\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "title": "Short Basket Title",\n'
        '  "summary": "Helpful 1-line Hinglish summary",\n'
        '  "items": [\n'
        '    {"name": "Lizol Floor Cleaner", "brand": "Lizol", "unit": "1 L", "category": "Groceries", "base_price": 199, "quantity": 1}\n'
        "  ]\n"
        "}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    body = {
        "contents": [{"parts": [{"text": system_prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {"temperature": 0.2}
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=18) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            return parse_json_block(raw_text)
    except Exception as e:
        print("Gemini basket planner fallback:", e)
        return None


@router.post("/refresh-products-live")
def refresh_products_live(payload: RefreshProductsRequest, db: Session = Depends(get_db)):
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
            "summary": "Kuch type karein — jaise 'Pakora banana h', 'Diwali ki safai ka saman', ya '₹500 ke andar breakfast'.",
            "items": [],
            "store_comparison": [],
            "cheapest_store": None,
            "budget": None,
            "total_estimated": 0
        }

    prompt_lower = prompt_raw.lower()
    budget = extract_budget(prompt_lower)
    servings = extract_servings(prompt_lower)
    is_household_query = any(w in prompt_lower for w in HOUSEHOLD_INTENT_WORDS)

    categories = {c.id: c.name for c in db.query(Category).all()}
    store_map = {s.id: s.name for s in db.query(Store).all()}

    selected_entries = []
    title = "SmartCart AI Basket"
    summary = ""

    # 1. Try Gemini 2.5 Flash + Google Search Grounding FIRST
    ai_plan = plan_basket_with_gemini(prompt_raw)
    if ai_plan and isinstance(ai_plan.get("items"), list) and ai_plan["items"]:
        title = ai_plan.get("title") or title
        summary = ai_plan.get("summary") or ""
        running_total = 0.0

        for entry in ai_plan["items"]:
            p_name = str(entry.get("name") or "").strip()
            if not is_valid_product_name(p_name):
                continue
            if not is_household_query and not is_food_item(p_name, entry.get("brand", "")):
                continue

            qty = max(1, int(entry.get("quantity", 1)))
            prod = upsert_google_discovered_item(db, entry)
            if not prod:
                continue

            built = build_product_payload(db, prod, categories, store_map, quantity=qty, reason="Google Live Price")
            if not built:
                continue

            cost = built["min_price"] * qty
            if budget and (running_total + cost) > budget:
                continue
            running_total += cost
            selected_entries.append(built)

    # 2. Smart Intent Template Fallback (if Gemini key not set or rate-limited)
    if not selected_entries:
        matched_template = None
        for key, tpl in INTENT_TEMPLATES.items():
            if key in prompt_lower:
                matched_template = tpl
                break

        candidate_items = []
        if matched_template:
            title = matched_template["title"] if is_household_query else f"{matched_template['title']} ({servings} Servings)"
            candidate_items = matched_template["search_items"]
        else:
            words = [
                w for w in re.findall(r"[a-zA-Z]+", prompt_lower)
                if len(w) > 2 and w not in HINDI_STOPWORDS
            ]
            if words:
                q_str = " ".join(words)
                if is_valid_product_name(q_str):
                    discovered = discover_products_from_google(db, q_str)
                    for d_prod in discovered:
                        built = build_product_payload(db, d_prod, categories, store_map, quantity=1, reason="Google Verified")
                        if built:
                            selected_entries.append(built)
                    title = f"Smart Basket: {q_str.title()}"
            elif budget:
                title = f"Smart Essentials Under ₹{int(budget)}"
                candidate_items = INTENT_TEMPLATES["breakfast"]["search_items"]

        running_total = 0.0
        for item_spec in candidate_items:
            prod = upsert_google_discovered_item(db, item_spec)
            if not prod:
                continue

            qty = 2 if (not is_household_query and servings >= 4 and any(k in prod.name.lower() for k in ["paneer", "milk", "bread", "dahi", "besan"])) else 1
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

        if selected_entries:
            budget_note = f" (₹{int(budget)} budget ke andar)" if budget else ""
            summary = f"Google se live prices aur actual product details fetch karke {len(selected_entries)} items select kiye gaye hain{budget_note}."
        else:
            summary = "Is request ke liye exact retail products nahi mile — thoda clear naam (jaise 'Diwali safai saman' ya 'Paneer recipe') likh kar try karein."

    # 3. Store-Wise Price Comparison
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