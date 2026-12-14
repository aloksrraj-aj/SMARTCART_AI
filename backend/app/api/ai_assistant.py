import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.category import Category
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.store import Store
from app.utils.google_product_sync import (
    batch_sync_products_live,
    call_gemini_json,
    cleanup_junk_products_with_gemini,
    discover_products_from_google,
    ensure_product_columns,
    resolve_images_in_parallel,
    save_gemini_product_to_db,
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
    batch_limit: Optional[int] = 8
    force: Optional[bool] = False


@router.get("/status")
def check_gemini_status():
    parsed, _, err = call_gemini_json(
        'Reply strictly with JSON: {"status": "connected"}',
        use_google_search=False,
        timeout=10
    )
    if err or not parsed:
        return {"ok": False, "error": err or "Unknown Gemini error"}
    return {"ok": True, "details": parsed}


@router.post("/cleanup-and-resync")
def cleanup_and_resync(db: Session = Depends(get_db)):
    cleanup_res = cleanup_junk_products_with_gemini(db)
    db.query(Product).update({Product.live_synced: False})
    db.commit()
    return {
        "status": "cleaned_and_queued_for_live_sync",
        "deleted_junk": cleanup_res.get("deleted", []),
        "remaining_products": cleanup_res.get("remaining", 0)
    }


@router.post("/refresh-products-live")
def refresh_products_live(payload: RefreshProductsRequest, db: Session = Depends(get_db)):
    """Fast batch sync: updates up to 10 products in ONE single Gemini API call."""
    ensure_product_columns(db)

    if payload.product_ids:
        query = db.query(Product).filter(Product.id.in_(payload.product_ids))
        if not payload.force:
            query = query.filter((Product.live_synced == False) | (Product.live_synced == None))
        targets = query.all()
    else:
        limit = max(1, min(payload.batch_limit or 8, 10))
        targets = (
            db.query(Product)
            .filter((Product.live_synced == False) | (Product.live_synced == None))
            .order_by(Product.id)
            .limit(limit)
            .all()
        )

    synced_count = batch_sync_products_live(db, targets)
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
            "summary": "Kuch type karein — jaise 'Puja ka saman lena h', 'Diwali safai', '4 logo ke liye paneer', ya '₹500 ke andar breakfast'.",
            "items": [],
            "store_comparison": [],
            "cheapest_store": None,
            "budget": None,
            "total_estimated": 0
        }

    categories = {c.id: c.name for c in db.query(Category).all()}
    stores = db.query(Store).all()
    store_map = {s.id: s.name for s in stores}

    existing_catalog = [
        {"name": p.name, "brand": p.brand, "unit": p.unit}
        for p in db.query(Product).limit(60).all()
    ]

    ai_prompt = (
        "You are SmartCart AI, an intelligent Indian Grocery, Puja, Household & Recipe Shopping Assistant.\n"
        f"User Query: '{prompt_raw}'\n"
        f"Existing Store Catalog Reference (prefer reusing exact names when they fit, otherwise suggest real Indian retail products): {json.dumps(existing_catalog)}\n\n"
        "Your Task:\n"
        "1. Understand the user's intent completely in Hindi, Hinglish, or English (recipes, servings, puja samagri, home cleaning, party snacks, personal care, budget limits in ₹).\n"
        "2. Select 4 to 6 REAL, specific Indian retail products (with authentic brands like Mangaldeep, Cycle, Amul, Fortune, Tata, Lizol, Harpic, Britannia) and their ACTUAL current selling prices in INR (₹) across Indian stores.\n"
        "3. Strictly respect any budget limit mentioned by the user.\n"
        "4. Never output raw user sentences or Hindi verbs as product names.\n"
        "5. Provide accurate, category-specific metadata (about, shelf_life, ingredients, storage_instructions, country_of_origin, is_packaged_food).\n\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "title": "Clear Basket Title",\n'
        '  "summary": "Helpful 1-line Hinglish explanation",\n'
        '  "budget": null,\n'
        '  "servings": 2,\n'
        '  "items": [\n'
        "    {\n"
        '      "name": "Mangaldeep Puja Agarbatti",\n'
        '      "brand": "Mangaldeep",\n'
        '      "unit": "100 g",\n'
        '      "category": "Groceries",\n'
        '      "base_price": 55,\n'
        '      "store_prices": {"blinkit": 56, "zepto": 58, "instamart": 56, "bigbasket": 54, "jiomart": 53, "dmart": 52, "amazon": 55, "flipkart": 55},\n'
        '      "quantity": 1,\n'
        '      "is_packaged_food": false,\n'
        '      "about": "Fragrant incense sticks crafted for daily prayers and festive rituals.",\n'
        '      "shelf_life": "Best before 24 months from date of manufacture",\n'
        '      "ingredients": "Natural aromatic herbs, bamboo sticks and essential oils",\n'
        '      "storage_instructions": "Store in a cool, dry place away from moisture",\n'
        '      "country_of_origin": "India"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    ai_plan, grounded_urls, err = call_gemini_json(ai_prompt, use_google_search=True, timeout=18)

    if err or not ai_plan or not isinstance(ai_plan.get("items"), list):
        raise HTTPException(
            status_code=502,
            detail=f"Gemini AI could not process the request ({err or 'Invalid AI response'})."
        )

    title = ai_plan.get("title") or "SmartCart AI Basket"
    summary = ai_plan.get("summary") or ""
    budget = ai_plan.get("budget")
    servings = ai_plan.get("servings") or 2

    valid_entries = [
        e for e in ai_plan["items"]
        if e.get("name") and float(e.get("base_price") or 0) > 0
    ]

    # Fetch verified images for all items in parallel (max ~3s total)
    img_map = resolve_images_in_parallel(valid_entries, grounded_urls=grounded_urls)

    selected_entries = []
    running_total = 0.0

    for entry in valid_entries:
        qty = max(1, int(entry.get("quantity", 1)))
        key = str(entry["name"]).strip().lower()
        prod = save_gemini_product_to_db(
            db,
            entry,
            resolved_image=img_map.get(key),
            stores_cache=stores
        )
        if not prod:
            continue

        built = build_product_payload(db, prod, categories, store_map, quantity=qty, reason="Gemini Google Search")
        if not built:
            continue

        if budget and (running_total + built["min_price"] * qty) > float(budget):
            qty = 1
            built["quantity"] = 1
            if (running_total + built["min_price"]) > float(budget):
                continue

        running_total += built["min_price"] * qty
        selected_entries.append(built)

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