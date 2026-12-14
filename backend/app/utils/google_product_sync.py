import html
import json
import os
import random
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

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
_SCHEMA_READY: bool = False

JUNK_PRODUCT_PHRASES = {
    "puja lena",
    "diwali safai karne",
    "pakora banana",
    "paneer banana",
    "saman lena",
}

BAD_IMAGE_PATTERNS = (
    ".gif",
    "wikimedia.org",
    "wikipedia.org",
    "favicon",
    "sprite",
    "avatar",
    "placeholder",
)


def is_valid_image_url(url: Optional[str]) -> bool:
    if not url or not isinstance(url, str) or not url.startswith("http"):
        return False
    low = url.lower()
    return not any(bad in low for bad in BAD_IMAGE_PATTERNS)


def format_full_product_title(name: str, brand: str = "") -> str:
    n = (name or "").strip()
    b = (brand or "").strip()
    if not b or b.lower() in {"fresh", "generic", "local"} or n.lower().startswith(b.lower()):
        return n
    return f"{b} {n}"


def auto_clean_stale_records(db: Session):
    """Runs once on startup: removes junk sentence-products and wipes old broken image URLs."""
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

            if p.image and not is_valid_image_url(p.image):
                p.image = None
                changed = True

        if changed:
            db.commit()
    except Exception:
        db.rollback()


def ensure_product_columns(db: Session):
    """Runs only once per server process so API endpoints stay fast."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return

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
    _SCHEMA_READY = True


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
        with urllib.request.urlopen(req, timeout=8, context=SSL_CTX) as resp:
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


def call_gemini_json(prompt: str, use_google_search: bool = True, timeout: int = 15) -> Tuple[Optional[dict], List[str], Optional[str]]:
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


def fetch_serper_product_image(name: str, brand: str = "", unit: str = "") -> Optional[str]:
    """Fetches real Indian product packshot via Serper.dev Google Images API (reliable Google CDN thumbnails)."""
    serper_key = (os.getenv("SERPER_API_KEY") or "").strip().strip('"').strip("'")
    if not serper_key:
        return None

    full_title = format_full_product_title(name, brand)
    query_str = f"{full_title} {unit} India product".strip()

    req = urllib.request.Request(
        "https://google.serper.dev/images",
        data=json.dumps({
            "q": query_str,
            "gl": "in",
            "hl": "en",
            "num": 5
        }).encode("utf-8"),
        headers={
            "X-API-KEY": serper_key,
            "Content-Type": "application/json"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for img_item in (data.get("images") or []):
                # Prefer Google CDN thumbnailUrl (fast, small, never hotlink-blocked)
                thumb = img_item.get("thumbnailUrl")
                if is_valid_image_url(thumb):
                    return thumb
                direct = img_item.get("imageUrl")
                if is_valid_image_url(direct):
                    return direct
    except Exception as e:
        print("Serper image lookup skipped:", e)
    return None


def fetch_strict_openfoodfacts_image(name: str, brand: str = "") -> Optional[str]:
    """Fast, strict OpenFoodFacts India lookup for food items."""
    full_title = format_full_product_title(name, brand)
    query = urllib.parse.quote_plus(full_title)
    url = f"https://in.openfoodfacts.org/cgi/search.pl?search_terms={query}&search_simple=1&action=process&json=1&page_size=4"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SmartCartAI/2.3 (Indian Grocery Comparison)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=3, context=SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            products = data.get("products") or []
            exp_tokens = [w for w in re.findall(r"[a-zA-Z]+", name.lower()) if len(w) > 2]
            brand_low = (brand or "").strip().lower()

            for p in products:
                off_name = (p.get("product_name_en") or p.get("product_name") or "").lower()
                off_brands = (p.get("brands") or "").lower()
                img = p.get("image_front_url") or p.get("image_front_small_url") or ""
                if not is_valid_image_url(img) or not off_name:
                    continue

                if brand_low and brand_low not in {"fresh", "generic", "fresho"}:
                    if brand_low not in off_brands and brand_low not in off_name:
                        continue

                if exp_tokens and all(tok in off_name for tok in exp_tokens):
                    return img
    except Exception:
        pass
    return None


def fetch_og_image_from_single_url(target_url: str, expected_tokens: List[str]) -> Optional[str]:
    if not target_url or not target_url.startswith("http"):
        return None
    try:
        req = urllib.request.Request(
            target_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"
            }
        )
        with urllib.request.urlopen(req, timeout=2.5, context=SSL_CTX) as resp:
            ctype = resp.headers.get("Content-Type", "")
            if "text/html" not in ctype:
                return None
            chunk = resp.read(45000).decode("utf-8", errors="ignore")
            low_chunk = chunk.lower()
            if expected_tokens and not any(tok in low_chunk for tok in expected_tokens):
                return None

            og_match = re.search(
                r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\'](https://[^"\']+)["\']',
                chunk,
                re.IGNORECASE
            ) or re.search(
                r'<meta[^>]+content=["\'](https://[^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
                chunk,
                re.IGNORECASE
            )
            if og_match:
                img_url = html.unescape(og_match.group(1)).strip()
                if is_valid_image_url(img_url):
                    return img_url
    except Exception:
        pass
    return None


def resolve_verified_product_image(
    name: str,
    brand: str,
    unit: str = "",
    is_packaged_food: bool = True,
    grounded_urls: Optional[List[str]] = None
) -> Optional[str]:
    """
    Priority order:
    1. Serper Google Images API (works for ALL products: food, puja, cleaning, vegetables)
    2. Strict OpenFoodFacts India (free food packshots)
    3. Grounded store og:image fallback
    """
    serper_img = fetch_serper_product_image(name, brand, unit)
    if serper_img:
        return serper_img

    if is_packaged_food:
        off_img = fetch_strict_openfoodfacts_image(name, brand)
        if off_img:
            return off_img

    if grounded_urls:
        tokens = [w for w in re.findall(r"[a-zA-Z]+", f"{brand} {name}".lower()) if len(w) > 3]
        for u in grounded_urls[:2]:
            og_img = fetch_og_image_from_single_url(u, tokens)
            if og_img:
                return og_img

    return None


def resolve_images_in_parallel(
    items: List[dict],
    grounded_urls: Optional[List[str]] = None,
    existing_images: Optional[Dict[str, str]] = None
) -> Dict[str, Optional[str]]:
    """Resolves missing images concurrently while skipping items already cached in Neon DB."""
    results: Dict[str, Optional[str]] = {}
    if not items:
        return results

    existing_images = existing_images or {}
    to_fetch = []
    for item in items:
        key = str(item.get("name") or "").strip().lower()
        if key in existing_images and is_valid_image_url(existing_images[key]):
            results[key] = existing_images[key]
        else:
            to_fetch.append(item)

    if not to_fetch:
        return results

    def _worker(item: dict) -> Tuple[str, Optional[str]]:
        name = str(item.get("name") or "").strip()
        brand = str(item.get("brand") or "").strip()
        unit = str(item.get("unit") or "").strip()
        is_pkg = bool(item.get("is_packaged_food", True))
        img = resolve_verified_product_image(name, brand, unit, is_packaged_food=is_pkg, grounded_urls=grounded_urls)
        return name.lower(), img

    with ThreadPoolExecutor(max_workers=min(5, len(to_fetch))) as pool:
        for key, img_url in pool.map(_worker, to_fetch):
            results[key] = img_url

    return results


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
    resolved_image: Optional[str] = None,
    existing_product: Optional[Product] = None,
    stores_cache: Optional[List[Store]] = None,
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

    if resolved_image and is_valid_image_url(resolved_image):
        product.image = resolved_image
    elif product.image and not is_valid_image_url(product.image):
        product.image = None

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
        stores = stores_cache if stores_cache is not None else db.query(Store).all()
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


def batch_sync_products_live(db: Session, products: List[Product]) -> int:
    ensure_product_columns(db)
    if not products:
        return 0

    req_list = [
        {"id": p.id, "name": p.name, "brand": p.brand, "unit": p.unit}
        for p in products
    ]
    prompt = (
        "You are an Indian grocery & retail pricing engine.\n"
        "For EACH product in this JSON list, provide its ACTUAL current selling prices in India (INR ₹) across Blinkit, Zepto, Swiggy Instamart, BigBasket, JioMart, DMart Ready, Amazon Fresh, and Flipkart Minutes, "
        "plus accurate packaging details (about, shelf_life, ingredients, storage_instructions, country_of_origin).\n"
        f"Products: {json.dumps(req_list)}\n\n"
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "products": [\n'
        "    {\n"
        '      "id": 1,\n'
        '      "base_price": 28,\n'
        '      "store_prices": {"blinkit": 28, "zepto": 29, "instamart": 28, "bigbasket": 27, "jiomart": 27, "dmart": 26, "amazon": 28, "flipkart": 28},\n'
        '      "about": "2-sentence accurate description without repeating the brand name twice.",\n'
        '      "shelf_life": "Actual shelf life / expiry duration",\n'
        '      "ingredients": "Actual ingredients or composition",\n'
        '      "storage_instructions": "Actual storage instructions",\n'
        '      "country_of_origin": "India"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    parsed, _, err = call_gemini_json(prompt, use_google_search=False, timeout=16)
    if err or not parsed or not isinstance(parsed.get("products"), list):
        return 0

    prod_map = {p.id: p for p in products}
    stores_cache = db.query(Store).all()
    updated = 0

    for item in parsed["products"]:
        pid = item.get("id")
        target_prod = prod_map.get(pid)
        if not target_prod or float(item.get("base_price") or 0) <= 0:
            continue

        item["name"] = target_prod.name
        item["brand"] = target_prod.brand
        item["unit"] = target_prod.unit
        save_gemini_product_to_db(
            db,
            item,
            resolved_image=None,
            existing_product=target_prod,
            stores_cache=stores_cache
        )
        updated += 1

    return updated


def sync_single_product_live(db: Session, product: Product, force: bool = False) -> Product:
    ensure_product_columns(db)

    if product.live_synced and not force and product.description and product.shelf_life:
        # Backfill missing photo quickly without re-calling Gemini
        if not is_valid_image_url(product.image):
            img_url = resolve_verified_product_image(product.name, product.brand, product.unit)
            if img_url:
                product.image = img_url
                db.commit()
                db.refresh(product)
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
        '  "about": "Accurate 2-sentence product description.",\n'
        '  "shelf_life": "Accurate shelf life / expiry duration for this specific item",\n'
        '  "ingredients": "Accurate ingredients or material composition",\n'
        '  "storage_instructions": "Accurate storage instructions",\n'
        '  "country_of_origin": "India"\n'
        "}"
    )

    parsed, grounded_urls, err = call_gemini_json(prompt, use_google_search=True, timeout=14)
    if parsed and float(parsed.get("base_price") or 0) > 0:
        img_url = product.image if (not force and is_valid_image_url(product.image)) else resolve_verified_product_image(
            product.name,
            product.brand,
            product.unit,
            is_packaged_food=bool(parsed.get("is_packaged_food", True)),
            grounded_urls=grounded_urls
        )
        return save_gemini_product_to_db(db, parsed, resolved_image=img_url, existing_product=product)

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
        '      "about": "100% pure chana dal besan ideal for pakoras, kadhi, and sweets.",\n'
        '      "shelf_life": "Best before 6 months from date of manufacture",\n'
        '      "ingredients": "100% Bengal Gram (Chana Dal)",\n'
        '      "storage_instructions": "Store in a cool, dry airtight container",\n'
        '      "country_of_origin": "India"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    parsed, grounded_urls, err = call_gemini_json(prompt, use_google_search=True, timeout=15)
    if not parsed or not isinstance(parsed.get("products"), list):
        return []

    valid_items = [it for it in parsed["products"][:3] if float(it.get("base_price") or 0) > 0 and it.get("name")]
    existing_map = {
        p.name.lower(): p.image
        for p in db.query(Product).all()
        if is_valid_image_url(p.image)
    }
    img_map = resolve_images_in_parallel(valid_items, grounded_urls=grounded_urls, existing_images=existing_map)
    stores_cache = db.query(Store).all()

    saved_list = []
    for item in valid_items:
        key = str(item["name"]).strip().lower()
        prod = save_gemini_product_to_db(
            db,
            item,
            resolved_image=img_map.get(key),
            stores_cache=stores_cache
        )
        if prod:
            saved_list.append(prod)

    return saved_list


def cleanup_junk_products_with_gemini(db: Session) -> dict:
    ensure_product_columns(db)
    all_prods = db.query(Product).all()
    if not all_prods:
        return {"deleted": [], "remaining": 0}

    for p in all_prods:
        if p.image and not is_valid_image_url(p.image):
            p.image = None
    db.commit()

    prod_list = [{"id": p.id, "name": p.name, "brand": p.brand} for p in all_prods]
    prompt = (
        "Inspect this list of product records from an Indian grocery database. "
        "Identify any IDs that are NOT real retail products (for example, raw Hindi/English user sentences or verb phrases like 'Puja Lena', 'Diwali Safai Karne', 'Pakora Banana'). "
        "Keep all real grocery, dairy, bakery, beverage, snack, personal care, household, and fresh produce items.\n"
        f"Products: {json.dumps(prod_list)}\n"
        'Respond ONLY with valid JSON: {"junk_ids": [123, 456]}'
    )

    parsed, _, err = call_gemini_json(prompt, use_google_search=False, timeout=14)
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