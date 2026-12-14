import html
import json
import os
import random
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.store import Store

SSL_CTX = ssl.create_default_context()

DEFAULT_GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]

_ACTIVE_GEMINI_MODEL: Optional[str] = None

JUNK_PRODUCT_PHRASES = {
    "puja lena",
    "diwali safai karne",
    "pakora banana",
    "paneer banana",
    "saman lena",
}


def format_full_product_title(name: str, brand: str = "") -> str:
    n = (name or "").strip()
    b = (brand or "").strip()
    if not b or b.lower() in {"fresh", "generic", "local"} or n.lower().startswith(b.lower()):
        return n
    return f"{b} {n}"


def auto_clean_stale_records(db: Session):
    """Deletes leftover sentence-products and clears old broken Wikimedia images so real packshots load."""
    try:
        all_prods = db.query(Product).all()
        changed = False
        for p in all_prods:
            low_name = (p.name or "").strip().lower()
            if low_name in JUNK_PRODUCT_PHRASES or low_name.endswith((" lena", " karne", " banana")):
                db.query(ProductPrice).filter(ProductPrice.product_id == p.id).delete()
                db.delete(p)
                changed = True
                continue

            if p.image and "wikimedia.org" in p.image:
                p.image = None
                p.live_synced = False
                changed = True

        if changed:
            db.commit()
    except Exception:
        db.rollback()


def ensure_product_columns(db: Session):
    alter_statements = [
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS description TEXT",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS shelf_life VARCHAR(255)",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS ingredients TEXT",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS storage_instructions VARCHAR(255)",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS country_of_origin VARCHAR(120)",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS live_synced BOOLEAN DEFAULT FALSE",
    ]
    for stmt in alter_statements:
        try:
            db.execute(text(stmt))
        except Exception:
            db.rollback()
    try:
        db.commit()
    except Exception:
        db.rollback()
    auto_clean_stale_records(db)


def parse_json_block(raw_text: str) -> Optional[dict]:
    if not raw_text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", raw_text, flags=re.IGNORECASE).replace("```", "").strip()
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return None
    return None


def _discover_models_for_key(api_key: str) -> List[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    req = urllib.request.Request(url, headers={"Content-Type": "application/json"})
    discovered = []
    try:
        with urllib.request.urlopen(req, timeout=10, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for m in data.get("models") or []:
                methods = m.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                raw_name = (m.get("name") or "").replace("models/", "").strip()
                low = raw_name.lower()
                if any(skip in low for skip in ["embedding", "imagen", "veo", "tts", "live", "robotics", "lyria", "banana", "audio"]):
                    continue
                if raw_name:
                    discovered.append(raw_name)
    except Exception as e:
        print("Model list discovery error:", e)

    discovered.sort(
        key=lambda name: (
            0 if "flash-lite" in name else
            1 if "hydrogen" in name else
            2 if "flash" in name else 3
        )
    )
    return discovered[:5]


def call_gemini_json(prompt: str, use_google_search: bool = True, timeout: int = 18) -> Tuple[Optional[dict], List[str], Optional[str]]:
    global _ACTIVE_GEMINI_MODEL

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip().strip('"').strip("'")
    if not api_key:
        return None, [], "GEMINI_API_KEY is not set on Render Environment Variables."

    env_model = (os.getenv("GEMINI_MODEL") or "").strip()
    candidate_models = []
    for m in ([env_model, _ACTIVE_GEMINI_MODEL] + DEFAULT_GEMINI_MODELS):
        if m and m not in candidate_models:
            candidate_models.append(m)

    last_error = None
    saw_404 = False

    def try_model_list(models_to_try: List[str]) -> Optional[Tuple[dict, List[str]]]:
        nonlocal last_error, saw_404
        global _ACTIVE_GEMINI_MODEL

        for model_name in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            search_modes = [True, False] if use_google_search else [False]

            for with_search in search_modes:
                body = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.15}
                }
                if with_search:
                    body["tools"] = [{"google_search": {}}]
                else:
                    body["generationConfig"]["responseMimeType"] = "application/json"

                req = urllib.request.Request(
                    url,
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )

                try:
                    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        candidates = data.get("candidates") or []
                        if not candidates:
                            last_error = f"{model_name} returned empty candidates."
                            continue

                        cand = candidates[0]
                        parts = cand.get("content", {}).get("parts", [])
                        raw_text = "".join(p.get("text", "") for p in parts)

                        grounded_urls = []
                        chunks = cand.get("groundingMetadata", {}).get("groundingChunks", [])
                        for ch in chunks:
                            uri = ch.get("web", {}).get("uri")
                            if uri and uri.startswith("http"):
                                grounded_urls.append(uri)

                        parsed = parse_json_block(raw_text)
                        if parsed is not None:
                            _ACTIVE_GEMINI_MODEL = model_name
                            return parsed, grounded_urls
                        last_error = f"{model_name} response could not be parsed as JSON."
                except urllib.error.HTTPError as e:
                    err_raw = e.read().decode("utf-8", errors="ignore")
                    err_msg = ""
                    try:
                        err_msg = json.loads(err_raw).get("error", {}).get("message", "")
                    except Exception:
                        err_msg = err_raw[:180]
                    last_error = f"HTTP {e.code}: {err_msg}" if err_msg else f"Gemini API HTTP {e.code}"
                    if e.code == 404:
                        saw_404 = True
                        break
                except Exception as e:
                    last_error = str(e)
        return None

    res = try_model_list(candidate_models)
    if res:
        return res[0], res[1], None

    if saw_404:
        discovered = [m for m in _discover_models_for_key(api_key) if m not in candidate_models]
        if discovered:
            res2 = try_model_list(discovered)
            if res2:
                return res2[0], res2[1], None

    return None, [], last_error


def fetch_strict_openfoodfacts_image(name: str, brand: str = "") -> Optional[str]:
    """Fetches packaged product photo from OpenFoodFacts India & World."""
    full_title = format_full_product_title(name, brand)
    query = urllib.parse.quote_plus(full_title)
    for host in ("in.openfoodfacts.org", "world.openfoodfacts.org"):
        url = f"https://{host}/cgi/search.pl?search_terms={query}&search_simple=1&action=process&json=1&page_size=6"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "SmartCartAI/2.1 (Indian Grocery Comparison)"}
        )
        try:
            with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                products = data.get("products") or []
                exp_tokens = [w for w in re.findall(r"[a-zA-Z]+", name.lower()) if len(w) > 2]
                brand_low = (brand or "").strip().lower()

                for p in products:
                    off_name = (p.get("product_name_en") or p.get("product_name") or "").lower()
                    off_brands = (p.get("brands") or "").lower()
                    img = p.get("image_front_url") or p.get("image_front_small_url") or p.get("image_url") or ""
                    if not img.startswith("http") or not off_name:
                        continue

                    if brand_low and brand_low not in {"fresh", "generic", "fresho"}:
                        if brand_low not in off_brands and brand_low not in off_name:
                            continue

                    if exp_tokens and all(tok in off_name for tok in exp_tokens):
                        return img
        except Exception:
            continue
    return None


def fetch_google_packshot_thumbnail(search_query: str) -> Optional[str]:
    """Extracts direct encrypted-tbn0 product packshot thumbnails from Google Images basic HTML."""
    if not search_query:
        return None
    q_enc = urllib.parse.quote_plus(f"{search_query} product pack India")
    url = f"https://www.google.com/search?q={q_enc}&tbm=isch&gbv=1"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; SM-G973F) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=7, context=SSL_CTX) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
            thumbs = re.findall(r'https://encrypted-tbn0\.gstatic\.com/images\?q=tbn:[^"\'&\s<>]+', page)
            if thumbs:
                return html.unescape(thumbs[0])
    except Exception:
        pass
    return None


def fetch_bing_packshot_thumbnail(search_query: str) -> Optional[str]:
    """Extracts direct Bing CDN product packshot thumbnail (tse1-4.mm.bing.net)."""
    if not search_query:
        return None
    q_enc = urllib.parse.quote_plus(f"{search_query} India buy online")
    url = f"https://www.bing.com/images/async?q={q_enc}&first=1&count=5&adlt=moderate"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=7, context=SSL_CTX) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
            tse = re.findall(r'https://tse\d+\.mm\.bing\.net/th\?id=OIP\.[^"\'&\s<>]+', page)
            if tse:
                return html.unescape(tse[0])
    except Exception:
        pass
    return None


def fetch_wikipedia_article_photo(topic_query: str) -> Optional[str]:
    """Fetches the main Wikipedia article thumbnail (great for fresh produce like Onion, Tomato, Potato)."""
    if not topic_query:
        return None
    q_enc = urllib.parse.quote_plus(topic_query)
    url = (
        f"https://en.wikipedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch={q_enc}&gsrlimit=1&prop=pageimages&piprop=thumbnail&pithumbsize=400&format=json"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SmartCartAI/2.1 (contact@smartcart.app)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            pages = data.get("query", {}).get("pages", {})
            for page in pages.values():
                thumb = page.get("thumbnail", {}).get("source")
                if thumb and thumb.startswith("http"):
                    return thumb
    except Exception:
        pass
    return None


def resolve_best_product_image(
    name: str,
    brand: str,
    unit: str,
    is_packaged_food: bool = True,
    image_search_query: str = "",
    wikimedia_query: str = "",
    grounded_urls: Optional[List[str]] = None
) -> Optional[str]:
    """Resolves clean retail product packshots (never random Commons statues or newspapers)."""
    full_title = format_full_product_title(name, brand)
    pack_query = image_search_query.strip() or f"{full_title} {unit}".strip()

    if is_packaged_food:
        off_img = fetch_strict_openfoodfacts_image(name, brand)
        if off_img:
            return off_img

    g_thumb = fetch_google_packshot_thumbnail(pack_query)
    if g_thumb:
        return g_thumb

    b_thumb = fetch_bing_packshot_thumbnail(pack_query)
    if b_thumb:
        return b_thumb

    # Use Wikipedia article main photo ONLY for raw whole produce / fresh ingredients
    if not is_packaged_food and wikimedia_query:
        wp_img = fetch_wikipedia_article_photo(wikimedia_query)
        if wp_img:
            return wp_img

    return None


def match_store_price(store_name: str, store_prices_map: dict, base_price: float) -> float:
    s_low = store_name.lower()
    for k, val in (store_prices_map or {}).items():
        if k.lower() in s_low or s_low in k.lower():
            try:
                v = float(val)
                if v > 0:
                    return round(v, 2)
            except Exception:
                pass

    if "dmart" in s_low:
        factor = 0.95
    elif "jiomart" in s_low:
        factor = 0.97
    elif "bigbasket" in s_low:
        factor = 0.98
    elif "zepto" in s_low:
        factor = 1.02
    elif "swiggy" in s_low or "instamart" in s_low:
        factor = 1.01
    else:
        factor = 1.00

    return max(5.0, round(base_price * factor))


def get_or_create_category_id(db: Session, category_name: str) -> int:
    cat_clean = (category_name or "Groceries").strip()
    all_cats = db.query(Category).all()
    if not all_cats:
        new_c = Category(name=cat_clean)
        db.add(new_c)
        db.commit()
        db.refresh(new_c)
        return new_c.id

    for c in all_cats:
        if c.name.lower() == cat_clean.lower():
            return c.id

    return all_cats[-1].id


def save_gemini_product_to_db(
    db: Session,
    item_data: dict,
    grounded_urls: Optional[List[str]] = None,
    existing_product: Optional[Product] = None
) -> Optional[Product]:
    ensure_product_columns(db)
    name = str(item_data.get("name") or "").strip()
    if not name:
        return existing_product

    brand = str(item_data.get("brand") or "Fresh").strip()
    unit = str(item_data.get("unit") or "1 pack").strip()
    category_name = str(item_data.get("category") or "Groceries").strip()
    base_price = float(item_data.get("base_price") or 0)
    store_prices_map = item_data.get("store_prices") or {}
    is_packaged_food = bool(item_data.get("is_packaged_food", True))
    image_search_query = str(item_data.get("image_search_query") or "").strip()
    wikimedia_query = str(item_data.get("wikimedia_query") or "").strip()

    product = existing_product or db.query(Product).filter(Product.name.ilike(name)).first()
    if not product:
        product = Product(
            name=name,
            brand=brand,
            unit=unit,
            category_id=get_or_create_category_id(db, category_name),
            live_synced=False
        )
        db.add(product)
        db.commit()
        db.refresh(product)
    else:
        if brand:
            product.brand = brand
        if unit:
            product.unit = unit

    resolved_img = resolve_best_product_image(
        name=product.name,
        brand=product.brand,
        unit=product.unit,
        is_packaged_food=is_packaged_food,
        image_search_query=image_search_query,
        wikimedia_query=wikimedia_query,
        grounded_urls=grounded_urls
    )
    if resolved_img:
        product.image = resolved_img

    if item_data.get("about"):
        product.description = str(item_data["about"]).strip()
    if item_data.get("shelf_life"):
        product.shelf_life = str(item_data["shelf_life"]).strip()
    if item_data.get("ingredients"):
        product.ingredients = str(item_data["ingredients"]).strip()
    if item_data.get("storage_instructions"):
        product.storage_instructions = str(item_data["storage_instructions"]).strip()
    if item_data.get("country_of_origin"):
        product.country_of_origin = str(item_data["country_of_origin"]).strip()

    if base_price > 0:
        stores = db.query(Store).all()
        existing_prices = {
            pp.store_id: pp
            for pp in db.query(ProductPrice).filter(ProductPrice.product_id == product.id).all()
        }
        for st in stores:
            real_p = match_store_price(st.name, store_prices_map, base_price)
            if st.id in existing_prices:
                existing_prices[st.id].price = float(real_p)
                if existing_prices[st.id].stock <= 0:
                    existing_prices[st.id].stock = random.randint(25, 90)
            else:
                db.add(ProductPrice(
                    product_id=product.id,
                    store_id=st.id,
                    price=float(real_p),
                    stock=random.randint(25, 90)
                ))
        product.live_synced = True

    db.commit()
    db.refresh(product)
    return product


def sync_single_product_live(db: Session, product: Product, force: bool = False) -> Product:
    ensure_product_columns(db)

    if product.live_synced and not force and product.description and product.shelf_life and product.image:
        return product

    full_title = format_full_product_title(product.name, product.brand)
    prompt = (
        f"You are an Indian retail & grocery data engine. Search Google for the exact Indian product: '{full_title} ({product.unit})'.\n"
        "Find its ACTUAL current selling prices in India (INR ₹) across Blinkit, Zepto, Swiggy Instamart, BigBasket, JioMart, DMart Ready, Amazon Fresh, and Flipkart Minutes, "
        "AND its accurate product details (About the product without repeating the brand name twice, real Shelf Life / Expiry duration, real Ingredients or Composition, real Storage Instructions, and Country of Origin).\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        f'  "name": "{product.name}",\n'
        f'  "brand": "{product.brand}",\n'
        f'  "unit": "{product.unit}",\n'
        '  "base_price": 28,\n'
        '  "store_prices": {"blinkit": 28, "zepto": 29, "instamart": 28, "bigbasket": 27, "jiomart": 27, "dmart": 26, "amazon": 28, "flipkart": 28},\n'
        '  "is_packaged_food": true,\n'
        '  "image_search_query": "Amul Taaza Toned Milk 500ml pouch India",\n'
        '  "wikimedia_query": "Milk",\n'
        '  "about": "Accurate 2-sentence product description.",\n'
        '  "shelf_life": "Accurate shelf life / expiry duration for this specific item",\n'
        '  "ingredients": "Accurate ingredients or material composition",\n'
        '  "storage_instructions": "Accurate storage instructions",\n'
        '  "country_of_origin": "India"\n'
        "}"
    )

    parsed, grounded_urls, err = call_gemini_json(prompt, use_google_search=True, timeout=16)
    if parsed and float(parsed.get("base_price") or 0) > 0:
        return save_gemini_product_to_db(db, parsed, grounded_urls=grounded_urls, existing_product=product)

    return product


def discover_products_from_google(db: Session, query_text: str) -> List[Product]:
    ensure_product_columns(db)
    q = (query_text or "").strip()
    if not q:
        return []

    prompt = (
        f"You are an Indian supermarket search engine. A user searched for: '{q}'.\n"
        "Understand what retail product(s) the user wants (in Hindi, Hinglish, or English). "
        "If the query is a real product or category, return up to 3 specific, real Indian retail products with accurate current Indian INR prices and specifications. "
        "If the query is gibberish or not a product, return {\"products\": []}.\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "products": [\n'
        "    {\n"
        '      "name": "Fortune Besan",\n'
        '      "brand": "Fortune",\n'
        '      "unit": "500 g",\n'
        '      "category": "Groceries",\n'
        '      "base_price": 58,\n'
        '      "store_prices": {"blinkit": 59, "zepto": 60, "instamart": 59, "bigbasket": 57, "jiomart": 56, "dmart": 55, "amazon": 58, "flipkart": 58},\n'
        '      "is_packaged_food": true,\n'
        '      "image_search_query": "Fortune Besan 500g pack India",\n'
        '      "wikimedia_query": "Chickpea flour",\n'
        '      "about": "100% pure chana dal besan ideal for pakoras, kadhi, and sweets.",\n'
        '      "shelf_life": "Best before 6 months from date of manufacture",\n'
        '      "ingredients": "100% Bengal Gram (Chana Dal)",\n'
        '      "storage_instructions": "Store in a cool, dry airtight container",\n'
        '      "country_of_origin": "India"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    parsed, grounded_urls, err = call_gemini_json(prompt, use_google_search=True, timeout=18)
    if not parsed or not isinstance(parsed.get("products"), list):
        return []

    saved_list = []
    for item in parsed["products"][:3]:
        if float(item.get("base_price") or 0) <= 0:
            continue
        prod = save_gemini_product_to_db(db, item, grounded_urls=grounded_urls)
        if prod:
            saved_list.append(prod)

    return saved_list


def cleanup_junk_products_with_gemini(db: Session) -> dict:
    ensure_product_columns(db)
    all_prods = db.query(Product).all()
    if not all_prods:
        return {"deleted": [], "remaining": 0}

    prod_list = [{"id": p.id, "name": p.name, "brand": p.brand} for p in all_prods]
    prompt = (
        "Inspect this list of product records from an Indian grocery database. "
        "Identify any IDs that are NOT real retail products (for example, raw Hindi/English user sentences or verb phrases like 'Puja Lena', 'Diwali Safai Karne', 'Pakora Banana'). "
        "Keep all real grocery, dairy, bakery, beverage, snack, personal care, household, and fresh produce items.\n"
        f"Products: {json.dumps(prod_list)}\n"
        'Respond ONLY with valid JSON: {"junk_ids": [123, 456]}'
    )

    parsed, _, err = call_gemini_json(prompt, use_google_search=False, timeout=15)
    deleted_names = []
    if parsed and isinstance(parsed.get("junk_ids"), list):
        junk_set = set(int(x) for x in parsed["junk_ids"] if str(x).isdigit())
        for p in all_prods:
            if p.id in junk_set:
                deleted_names.append(p.name)
                db.query(ProductPrice).filter(ProductPrice.product_id == p.id).delete()
                db.delete(p)
        db.commit()

    return {
        "deleted": deleted_names,
        "remaining": db.query(Product).count(),
        "error": err
    }