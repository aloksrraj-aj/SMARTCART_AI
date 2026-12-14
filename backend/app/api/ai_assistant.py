import json
import os
import re
import urllib.error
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

router = APIRouter(
    prefix="/ai",
    tags=["AI Grocery Assistant"]
)


class AssistantRequest(BaseModel):
    prompt: str
    pincode: Optional[str] = None


RECIPE_KEYWORDS = {
    "paneer": {
        "title": "Paneer Dish Ingredients",
        "keywords": ["paneer", "butter", "cream", "milk", "curd", "dahi", "tomato", "onion", "masala", "oil", "ghee", "atta", "roti", "bread"],
        "default_servings": 4
    },
    "breakfast": {
        "title": "Smart Breakfast Combo",
        "keywords": ["milk", "bread", "butter", "jam", "oats", "cornflakes", "muesli", "curd", "dahi", "paneer", "tea", "chai", "coffee", "banana", "apple", "juice", "biscuit", "rusk", "poha"],
        "default_servings": 2
    },
    "nashta": {
        "title": "Morning Nashta Basket",
        "keywords": ["milk", "bread", "butter", "jam", "oats", "curd", "dahi", "tea", "chai", "coffee", "biscuit", "rusk", "namkeen", "juice"],
        "default_servings": 2
    },
    "chai": {
        "title": "Evening Chai & Snacks Combo",
        "keywords": ["tea", "chai", "milk", "sugar", "chini", "biscuit", "rusk", "namkeen", "bhujia", "chips", "cookies", "samosa"],
        "default_servings": 2
    },
    "snacks": {
        "title": "Tasty Snacks Basket",
        "keywords": ["chips", "namkeen", "bhujia", "biscuit", "cookies", "chocolate", "juice", "cold drink", "cola", "popcorn", "nuts"],
        "default_servings": 2
    },
    "dal": {
        "title": "Dal Chawal / Ghar Ka Khana",
        "keywords": ["dal", "rice", "chawal", "atta", "ghee", "oil", "salt", "namak", "turmeric", "haldi", "masala", "curd", "dahi"],
        "default_servings": 4
    },
    "sandwich": {
        "title": "Veg Cheese / Paneer Sandwich Kit",
        "keywords": ["bread", "butter", "cheese", "paneer", "ketchup", "sauce", "mayo", "mayonnaise", "milk", "juice"],
        "default_servings": 2
    },
    "pasta": {
        "title": "Creamy Pasta Ingredients",
        "keywords": ["pasta", "cheese", "milk", "butter", "cream", "sauce", "ketchup", "oil", "oregano"],
        "default_servings": 2
    },
    "maggi": {
        "title": "Instant Noodles & Drink Combo",
        "keywords": ["maggi", "noodles", "pasta", "butter", "cheese", "ketchup", "juice", "cola", "cold drink"],
        "default_servings": 2
    },
    "kheer": {
        "title": "Shahi Kheer Ingredients",
        "keywords": ["milk", "rice", "chawal", "sugar", "chini", "ghee", "cardamom", "elaichi", "almond", "badam", "cashew", "kaju"],
        "default_servings": 4
    },
    "healthy": {
        "title": "Healthy Daily Essentials",
        "keywords": ["milk", "curd", "dahi", "paneer", "oats", "muesli", "honey", "almond", "juice", "brown bread"],
        "default_servings": 2
    }
}

CATEGORY_HINTS = {
    "dairy": ["Dairy"],
    "milk": ["Dairy"],
    "bakery": ["Bakery"],
    "bread": ["Bakery"],
    "drink": ["Beverages"],
    "beverage": ["Beverages"],
    "juice": ["Beverages"],
    "snack": ["Snacks"],
    "grocery": ["Groceries"],
    "groceries": ["Groceries"],
    "ration": ["Groceries"]
}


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


def try_gemini_selection(prompt: str, catalog: list) -> Optional[dict]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not catalog:
        return None

    compact_catalog = [
        {
            "id": item["id"],
            "name": item["name"],
            "brand": item["brand"],
            "unit": item["unit"],
            "category": item["category"],
            "min_price": item["min_price"]
        }
        for item in catalog[:80]
    ]

    system_prompt = (
        "You are SmartCart AI Grocery & Recipe Assistant for an Indian quick-commerce app. "
        "Given the user's Hindi/Hinglish/English request and the available product catalog JSON, "
        "select the best matching products from the catalog ONLY. Respect any budget limit strictly using min_price * quantity. "
        "Respond strictly as valid JSON with keys: "
        '{"title": string, "summary": string, "items": [{"id": int, "quantity": int, "reason": string}], "missing_items": [string]}.'
    )

    body = {
        "contents": [
            {
                "parts": [
                    {
                        "text": f"{system_prompt}\n\nUser Prompt: {prompt}\n\nAvailable Catalog:\n{json.dumps(compact_catalog)}"
                    }
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json"
        }
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
    except Exception as e:
        print("Gemini AI fallback triggered:", e)
        return None


@router.post("/assistant")
def smart_grocery_assistant(payload: AssistantRequest, db: Session = Depends(get_db)):
    prompt_raw = (payload.prompt or "").strip()
    if not prompt_raw:
        return {
            "title": "SmartCart AI Assistant",
            "summary": "Kuch type karein — jaise '4 logo ke liye paneer banana hai' ya '₹500 ke andar breakfast items batao'.",
            "items": [],
            "store_comparison": [],
            "cheapest_store": None,
            "budget": None,
            "total_estimated": 0,
            "missing_items": []
        }

    prompt_lower = prompt_raw.lower()
    budget = extract_budget(prompt_lower)
    servings = extract_servings(prompt_lower)

    # Load products, categories, stores, and prices
    products = db.query(Product).all()
    categories = {c.id: c.name for c in db.query(Category).all()}
    stores = db.query(Store).all()
    prices = db.query(ProductPrice).all()

    price_by_product = {}
    for pp in prices:
        price_by_product.setdefault(pp.product_id, []).append(pp)

    store_map = {s.id: s.name for s in stores}

    catalog = []
    for p in products:
        p_prices = price_by_product.get(p.id, [])
        if not p_prices:
            continue
        valid_prices = [float(pp.price) for pp in p_prices if getattr(pp, "price", None) is not None]
        if not valid_prices:
            continue
        min_p = min(valid_prices)
        store_breakdown = [
            {
                "store_id": pp.store_id,
                "store_name": store_map.get(pp.store_id, f"Store {pp.store_id}"),
                "price": float(pp.price)
            }
            for pp in p_prices
            if getattr(pp, "price", None) is not None
        ]
        catalog.append({
            "id": p.id,
            "name": p.name,
            "brand": p.brand,
            "image": p.image,
            "unit": p.unit,
            "category_id": p.category_id,
            "category": categories.get(p.category_id, "Groceries"),
            "min_price": min_p,
            "store_prices": store_breakdown
        })

    catalog_by_id = {item["id"]: item for item in catalog}

    # 1. Try Gemini if GEMINI_API_KEY is configured
    ai_plan = try_gemini_selection(prompt_raw, catalog)
    selected_entries = []
    title = "SmartCart AI Basket"
    summary = ""
    missing_items = []

    if ai_plan and isinstance(ai_plan.get("items"), list):
        title = ai_plan.get("title") or title
        summary = ai_plan.get("summary") or ""
        missing_items = ai_plan.get("missing_items") or []
        running_total = 0.0
        for entry in ai_plan["items"]:
            pid = entry.get("id")
            qty = max(1, int(entry.get("quantity", 1)))
            prod = catalog_by_id.get(pid)
            if not prod:
                continue
            cost = prod["min_price"] * qty
            if budget and (running_total + cost) > budget:
                continue
            running_total += cost
            selected_entries.append({
                **prod,
                "quantity": qty,
                "reason": entry.get("reason", "AI recommended")
            })

    # 2. Built-in Smart Rule & Budget Engine (works 100% offline / zero API key)
    if not selected_entries:
        matched_recipe = None
        for key, recipe in RECIPE_KEYWORDS.items():
            if key in prompt_lower:
                matched_recipe = recipe
                break

        target_keywords = []
        target_categories = []

        if matched_recipe:
            title = f"{matched_recipe['title']} ({servings} Servings)"
            target_keywords.extend(matched_recipe["keywords"])
        else:
            words = [w for w in re.findall(r"[a-zA-Z]+", prompt_lower) if len(w) > 2]
            target_keywords.extend(words)
            if budget:
                title = f"Smart Basket Under ₹{int(budget)}"

        for hint_word, cat_names in CATEGORY_HINTS.items():
            if hint_word in prompt_lower:
                target_categories.extend(cat_names)

        scored = []
        for item in catalog:
            name_lower = f"{item['name']} {item['brand']} {item['category']}".lower()
            score = 0
            for kw in target_keywords:
                if kw in name_lower:
                    score += 3
            if item["category"] in target_categories:
                score += 2
            if score > 0 or budget:
                scored.append((score, item["min_price"], item))

        # Prioritize keyword matches first, then cheapest price
        scored.sort(key=lambda x: (-x[0], x[1]))

        # If no specific keyword matched and no budget given, pick top budget-friendly essentials
        if not any(s[0] > 0 for s in scored) and not budget:
            scored = [(1, item["min_price"], item) for item in sorted(catalog, key=lambda x: x["min_price"])[:6]]
            title = "Smart Value Essentials Basket"

        running_total = 0.0
        max_items = 8 if budget else 6

        for score, min_p, item in scored:
            if len(selected_entries) >= max_items:
                break
            if not budget and score == 0:
                continue

            qty = 2 if (servings >= 4 and any(k in item["name"].lower() for k in ["paneer", "milk", "bread", "curd", "dahi"])) else 1
            if budget and (item["min_price"] * qty) > budget:
                qty = 1
            cost = item["min_price"] * qty

            if budget and (running_total + cost) > budget:
                continue

            running_total += cost
            selected_entries.append({
                **item,
                "quantity": qty,
                "reason": f"Best match ({item['category']})"
            })

        if selected_entries:
            budget_note = f" within your ₹{int(budget)} budget" if budget else ""
            summary = f"{len(selected_entries)} items select kiye gaye hain{budget_note} ({servings} servings ke hisaab se)."
        else:
            summary = "Is query ya budget ke hisaab se matching products nahi mile. Thoda bada budget ya doosra item try karein."

    # 3. Calculate Store-Wise Total Comparison for Selected Basket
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
        "cheapest_store": cheapest_store,
        "missing_items": missing_items
    }