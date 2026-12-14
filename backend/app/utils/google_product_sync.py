import html
import json
import os
import random
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.store import Store

# Reference Indian retail prices (INR) used ONLY when live Google/web lookup is rate-limited
INDIAN_MARKET_BASELINE = {
    "amul taaza milk": 28.0,
    "amul gold milk": 66.0,
    "mother dairy toned milk": 28.0,
    "amul butter": 275.0,
    "amul cheese slices": 140.0,
    "britannia bread": 45.0,
    "harvest gold bread": 45.0,
    "britannia marie gold": 40.0,
    "parle-g": 85.0,
    "good day cookies": 45.0,
    "oreo vanilla": 35.0,
    "maggi noodles": 56.0,
    "yippee noodles": 55.0,
    "aashirvaad atta": 235.0,
    "fortune atta": 225.0,
    "india gate basmati rice": 540.0,
    "daawat basmati rice": 520.0,
    "fortune sunflower oil": 135.0,
    "saffola gold oil": 165.0,
    "tata salt": 28.0,
    "catch black pepper": 95.0,
    "everest garam masala": 86.0,
    "mdh kitchen king": 84.0,
    "tata tea gold": 265.0,
    "red label tea": 245.0,
    "nescafe classic": 340.0,
    "bru instant coffee": 275.0,
    "coca-cola": 42.0,
    "pepsi": 40.0,
    "sprite": 42.0,
    "thumbs up": 42.0,
    "real mixed fruit juice": 115.0,
    "tropicana orange juice": 120.0,
    "kissan tomato ketchup": 115.0,
    "veeba mayonnaise": 99.0,
    "nutella hazelnut spread": 365.0,
    "dabur honey": 215.0,
    "colgate strong teeth": 110.0,
    "closeup toothpaste": 95.0,
    "lux soap": 48.0,
    "dove soap": 65.0,
    "lifebuoy soap": 36.0,
    "clinic plus shampoo": 185.0,
    "head & shoulders shampoo": 285.0,
    "surf excel detergent": 215.0,
    "ariel detergent": 225.0,
    "harpic toilet cleaner": 195.0,
    "lizol floor cleaner": 199.0,
    "vim dishwash liquid": 155.0,
    "colin glass cleaner": 99.0,
    "dettol antiseptic liquid": 189.0,
    "chicken": 145.0,
    "fresh chicken": 145.0,
    "fresh onion": 36.0,
    "onion": 36.0,
    "fresh tomato": 40.0,
    "tomato": 40.0,
    "fresh potato": 30.0,
    "potato": 30.0,
    "fortune besan": 58.0,
    "besan": 58.0,
    "amul fresh paneer": 92.0,
    "paneer": 92.0,
    "tata sampann toor dal": 168.0,
    "rajdhani poha": 48.0,
    "amul pure ghee": 315.0,
    "amul masti dahi": 35.0,
}

WIKIMEDIA_SEARCH_HINTS = {
    "onion": "Red onions vegetable",
    "tomato": "Fresh red tomatoes",
    "potato": "Raw potatoes vegetable",
    "chicken": "Raw chicken meat cuts",
    "paneer": "Paneer Indian cottage cheese",
    "besan": "Chickpea flour gram flour",
    "poha": "Flattened rice poha",
    "garlic": "Garlic bulbs",
    "ginger": "Fresh ginger root",
    "banana": "Bananas fruit",
    "apple": "Red apples fruit",
    "cleaner": "Household cleaning spray bottle",
    "detergent": "Laundry detergent powder",
}

INVALID_PRODUCT_WORDS = {
    "karne", "banana", "banane", "banani", "banao", "chahiye", "batao",
    "saman", "items", "safai", "logo", "andar", "khana", "nashta"
}


def is_valid_product_name(name: str) -> bool:
    """Blocks raw Hindi sentences from ever being saved as fake product names."""
    if not name or len(name.strip()) < 2 or len(name.strip()) > 75:
        return False
    tokens = set(re.findall(r"[a-zA-Z]+", name.lower()))
    if tokens & INVALID_PRODUCT_WORDS:
        return False
    return True


def format_full_product_title(name: str, brand: str = "") -> str:
    n = (name or "").strip()
    b = (brand or "").strip()
    if not b or n.lower().startswith(b.lower()):
        return n
    return f"{b} {n}"


def cleanup_invalid_products(db: Session):
    """Automatically deletes any junk sentence-products (e.g. 'Diwali Safai Karne') from Neon DB."""
    try:
        all_prods = db.query(Product).all()
        deleted = False
        for p in all_prods:
            if not is_valid_product_name(p.name):
                db.query(ProductPrice).filter(ProductPrice.product_id == p.id).delete()
                db.delete(p)
                deleted = True
        if deleted:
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
    cleanup_invalid_products(db)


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


def is_matching_off_product(expected_name: str, off_product_name: str) -> bool:
    if not off_product_name:
        return False
    exp_low = expected_name.lower()
    off_low = off_product_name.lower()

    if "chicken" in exp_low and "egg" in off_low and "chicken" not in off_low:
        return False
    if "onion" in exp_low and "onion" not in off_low:
        return False

    ignore = {"fresh", "the", "with", "and", "pack", "indian", "pure"}
    exp_tokens = [w for w in re.findall(r"[a-zA-Z]+", exp_low) if len(w) > 2 and w not in ignore]
    if not exp_tokens:
        return False

    matches = sum(1 for tok in exp_tokens if tok in off_low)
    return matches >= max(1, len(exp_tokens) // 2)


def fetch_openfoodfacts_data(name: str, brand: str = "") -> dict:
    low = f"{name} {brand}".lower()
    # Skip OpenFoodFacts for raw whole produce, raw meat, or household cleaners/soaps
    if any(k in low for k in [
        "onion", "tomato", "potato", "chicken", "mutton", "fish", "ginger", "garlic",
        "cleaner", "lizol", "harpic", "detergent", "surf", "ariel", "vim", "colin", "soap", "shampoo"
    ]):
        return {}

    search_term = format_full_product_title(name, brand)
    query = urllib.parse.quote_plus(search_term)
    url = f"https://in.openfoodfacts.org/cgi/search.pl?search_terms={query}&search_simple=1&action=process&json=1&page_size=5"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SmartCartAI/1.0 (Indian Grocery Comparison App)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            products = data.get("products") or []
            for p in products:
                off_name = p.get("product_name_en") or p.get("product_name") or ""
                if not is_matching_off_product(name, off_name):
                    continue
                img = p.get("image_front_url") or p.get("image_url") or ""
                ing = p.get("ingredients_text_en") or p.get("ingredients_text") or ""
                generic = p.get("generic_name_en") or p.get("generic_name") or ""
                origins = p.get("origins") or p.get("countries") or ""
                if img or ing or generic:
                    return {
                        "image": img if img.startswith("http") else None,
                        "ingredients": ing.strip() if ing else None,
                        "about": generic.strip() if generic else None,
                        "country_of_origin": origins.split(",")[0].strip() if origins else None,
                    }
    except Exception as e:
        print("OpenFoodFacts lookup skipped:", e)
    return {}


def fetch_wikimedia_image(name: str) -> Optional[str]:
    low = name.lower()
    search_q = name
    for key, hint in WIKIMEDIA_SEARCH_HINTS.items():
        if key in low:
            search_q = hint
            break

    encoded = urllib.parse.quote_plus(search_q)
    url = (
        f"https://commons.wikimedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch=filetype:bitmap+{encoded}&gsrnamespace=6&gsrlimit=3"
        f"&prop=imageinfo&iiprop=url&iiurlwidth=400&format=json"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SmartCartAI/1.0 (contact@smartcart.local)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            pages = data.get("query", {}).get("pages", {})
            for page in pages.values():
                info = (page.get("imageinfo") or [{}])[0]
                thumb = info.get("thumburl") or info.get("url")
                if thumb and thumb.startswith("http"):
                    return thumb
    except Exception as e:
        print("Wikimedia image lookup skipped:", e)
    return None


def fetch_bing_product_image(name: str, brand: str = "", unit: str = "") -> Optional[str]:
    full_title = format_full_product_title(name, brand)
    q = urllib.parse.quote_plus(f"{full_title} {unit} India".strip())
    url = f"https://www.bing.com/images/search?q={q}&first=1&form=HDRSC2"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
            turls = re.findall(r'"turl":"(https://tse\d+\.mm\.bing\.net/th\?[^"]+)"', page)
            if turls:
                return turls[0].replace("\\u0026", "&")
    except Exception as e:
        print("Bing image lookup skipped:", e)
    return None


def get_realistic_specs(name: str, brand: str, unit: str, off_data: dict) -> dict:
    """Returns category-accurate Indian product details (Cleaning, Personal Care, Meat, Produce, Dairy, Packaged)."""
    full_title = format_full_product_title(name, brand)
    low = full_title.lower()

    if any(k in low for k in ["cleaner", "lizol", "harpic", "detergent", "surf", "ariel", "vim", "dishwash", "colin", "phenyl", "antiseptic", "dettol"]):
        return {
            "about": f"{full_title} ({unit}) — effective household cleaning & disinfectant solution for spotless home hygiene.",
            "shelf_life": "Best before 24 months from date of manufacture (printed on bottle/pack)",
            "ingredients": "Active Surfactants, Disinfectant Agents, Aqua & Fragrance (Refer to pack label)",
            "storage_instructions": "Keep tightly closed in a cool place away from children and direct sunlight",
            "country_of_origin": "India",
        }

    if any(k in low for k in ["soap", "shampoo", "toothpaste", "colgate", "closeup", "dove", "lifebuoy", "lux", "handwash", "facewash"]):
        return {
            "about": f"{full_title} ({unit}) — daily personal care & hygiene essential formulated for gentle protection.",
            "shelf_life": "Best before 24 to 36 months from date of manufacture",
            "ingredients": "Cleansing Agents, Moisturizers, Aqua & Fragrance (See pack label)",
            "storage_instructions": "Store in a cool, dry place away from direct heat",
            "country_of_origin": "India",
        }

    if any(k in low for k in ["chicken", "mutton", "fish", "prawns", "meat"]):
        return {
            "about": f"{full_title} ({unit}) — hygienically cleaned and chilled fresh poultry/meat cut ready for cooking.",
            "shelf_life": "Best before 1–2 days from packaging when chilled (0°C to 4°C), or up to 3 months frozen (-18°C)",
            "ingredients": "100% Fresh Cleaned Chicken (No added preservatives)",
            "storage_instructions": "Keep chilled at 0°C to 4°C or freeze at -18°C immediately",
            "country_of_origin": "India",
        }

    if any(k in low for k in ["onion", "tomato", "potato", "ginger", "garlic", "coriander", "chilli", "vegetable", "banana", "apple", "fruit"]):
        clean_veg = re.sub(r"^fresh\s+", "", name.strip(), flags=re.IGNORECASE)
        return {
            "about": f"{full_title} ({unit}) — farm-fresh handpicked produce sourced directly from Indian mandis.",
            "shelf_life": "Best consumed within 3–5 days of delivery",
            "ingredients": f"100% Fresh {clean_veg}",
            "storage_instructions": "Store in a cool, dry, well-ventilated basket away from moisture",
            "country_of_origin": "India",
        }

    if any(k in low for k in ["taaza milk", "toned milk", "gold milk", "fresh milk", "paneer", "curd", "dahi", "bread"]):
        return {
            "about": off_data.get("about") or f"{full_title} ({unit}) — fresh daily dairy/bakery essential delivered cold.",
            "shelf_life": "Best before 2–5 days from date of packaging (Keep refrigerated)",
            "ingredients": off_data.get("ingredients") or "Pasteurised Milk / Fresh Dairy Cultures (see pack)",
            "storage_instructions": "Keep refrigerated at 4°C or below at all times",
            "country_of_origin": off_data.get("country_of_origin") or "India",
        }

    return {
        "about": off_data.get("about") or f"{full_title} ({unit}) — genuine packaged grocery product across Indian quick-commerce stores.",
        "shelf_life": "Best before 6 to 12 months from date of manufacture (printed on pack)",
        "ingredients": off_data.get("ingredients") or "Refer to FSSAI nutritional & ingredient label on pack",
        "storage_instructions": "Store in a cool, dry place away from direct sunlight",
        "country_of_origin": off_data.get("country_of_origin") or "India",
    }


def get_baseline_price(name: str, brand: str = "") -> Optional[float]:
    full_low = format_full_product_title(name, brand).lower()
    name_low = name.strip().lower()
    for key, price in INDIAN_MARKET_BASELINE.items():
        if key == name_low or key == full_low or key in full_low:
            return price
    return None


def fetch_web_prices(name: str, brand: str = "", unit: str = "") -> dict:
    full_title = format_full_product_title(name, brand)
    q = urllib.parse.quote_plus(f"{full_title} {unit} price India blinkit bigbasket jiomart zepto".strip())
    url = f"https://html.duckduckgo.com/html/?q={q}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
        }
    )

    store_prices = {}
    all_prices = []

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
            titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', page, re.DOTALL)
            snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', page, re.DOTALL)

            for idx in range(min(6, max(len(titles), len(snippets)))):
                t_txt = html.unescape(re.sub(r"<.*?>", " ", titles[idx])) if idx < len(titles) else ""
                s_txt = html.unescape(re.sub(r"<.*?>", " ", snippets[idx])) if idx < len(snippets) else ""
                combined = f"{t_txt} {s_txt}".strip()

                found = [
                    float(m.replace(",", ""))
                    for m in re.findall(r"(?:₹|Rs\.?|INR)\s*(\d+(?:,\d+)*(?:\.\d+)?)", combined, re.IGNORECASE)
                ]
                valid = [p for p in found if 10 <= p <= 3000]
                all_prices.extend(valid)

                if valid:
                    low_comb = combined.lower()
                    for st_key in ["blinkit", "zepto", "instamart", "swiggy", "bigbasket", "jiomart", "dmart", "amazon", "flipkart"]:
                        if st_key in low_comb and st_key not in store_prices:
                            store_prices[st_key] = valid[0]
    except Exception as e:
        print("Web price lookup skipped:", e)

    median_price = None
    if all_prices:
        all_prices.sort()
        median_price = all_prices[len(all_prices) // 2]

    return {
        "median_price": median_price,
        "store_prices": store_prices,
    }


def fetch_live_google_product_data(name: str, brand: str = "", unit: str = "") -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    full_title = format_full_product_title(name, brand)
    off_data = fetch_openfoodfacts_data(name, brand)

    image_url = (
        off_data.get("image")
        or fetch_bing_product_image(name, brand, unit)
        or fetch_wikimedia_image(name)
    )

    specs = get_realistic_specs(name, brand, unit, off_data)

    if api_key:
        prompt = (
            f"Search Google for the exact Indian retail product: '{full_title} ({unit})'.\n"
            "Find its ACTUAL current selling prices in India (INR ₹) across Blinkit, Zepto, Swiggy Instamart, BigBasket, JioMart, DMart Ready, Amazon Fresh, and Flipkart Minutes, "
            "AND its actual packaging specifications (About the product, Shelf life / Expiry duration, Ingredients/Composition, Storage instructions, Country of origin).\n"
            "Respond ONLY with valid JSON:\n"
            "{\n"
            '  "base_price": 28,\n'
            '  "store_prices": {"blinkit": 28, "zepto": 29, "instamart": 28, "bigbasket": 27, "jiomart": 27, "dmart": 26, "amazon": 28, "flipkart": 28},\n'
            '  "about": "2-sentence accurate product description",\n'
            '  "shelf_life": "Actual shelf life / best-before period",\n'
            '  "ingredients": "Actual ingredients or composition",\n'
            '  "storage_instructions": "Actual storage instructions",\n'
            '  "country_of_origin": "India"\n'
            "}"
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.1}
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=16) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = parse_json_block(raw_text)
                if parsed and float(parsed.get("base_price") or 0) > 0:
                    return {
                        "base_price": round(float(parsed["base_price"]), 2),
                        "store_prices": parsed.get("store_prices") or {},
                        "image": image_url,
                        "about": parsed.get("about") or specs["about"],
                        "shelf_life": parsed.get("shelf_life") or specs["shelf_life"],
                        "ingredients": parsed.get("ingredients") or specs["ingredients"],
                        "storage_instructions": parsed.get("storage_instructions") or specs["storage_instructions"],
                        "country_of_origin": parsed.get("country_of_origin") or specs["country_of_origin"],
                    }
        except Exception as e:
            print("Gemini grounding fallback:", e)

    web_info = fetch_web_prices(name, brand, unit)
    base_price = web_info.get("median_price") or get_baseline_price(name, brand) or 65.0

    return {
        "base_price": round(float(base_price), 2),
        "store_prices": web_info.get("store_prices") or {},
        "image": image_url,
        "about": specs["about"],
        "shelf_life": specs["shelf_life"],
        "ingredients": specs["ingredients"],
        "storage_instructions": specs["storage_instructions"],
        "country_of_origin": specs["country_of_origin"],
    }


def match_store_price(store_name: str, store_prices_map: dict, base_price: float) -> float:
    s_low = store_name.lower()
    for k, val in store_prices_map.items():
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


def sync_single_product_live(db: Session, product: Product, force: bool = False) -> Product:
    ensure_product_columns(db)

    baseline = get_baseline_price(product.name, product.brand)
    existing_prices = db.query(ProductPrice).filter(ProductPrice.product_id == product.id).all()
    has_unrealistic_price = False
    if baseline and existing_prices:
        avg_p = sum(pp.price for pp in existing_prices) / len(existing_prices)
        if abs(avg_p - baseline) / baseline > 0.35:
            has_unrealistic_price = True

    if product.live_synced and not force and not has_unrealistic_price and product.description and product.shelf_life:
        return product

    live_data = fetch_live_google_product_data(product.name, product.brand, product.unit)

    if live_data.get("image"):
        product.image = live_data["image"]
    if live_data.get("about"):
        product.description = live_data["about"]
    if live_data.get("shelf_life"):
        product.shelf_life = live_data["shelf_life"]
    if live_data.get("ingredients"):
        product.ingredients = live_data["ingredients"]
    if live_data.get("storage_instructions"):
        product.storage_instructions = live_data["storage_instructions"]
    if live_data.get("country_of_origin"):
        product.country_of_origin = live_data["country_of_origin"]

    base_price = live_data.get("base_price")
    store_prices_map = live_data.get("store_prices") or {}

    if base_price and base_price > 0:
        stores = db.query(Store).all()
        price_by_store = {pp.store_id: pp for pp in existing_prices}

        for st in stores:
            real_p = match_store_price(st.name, store_prices_map, base_price)
            if st.id in price_by_store:
                price_by_store[st.id].price = float(real_p)
                if price_by_store[st.id].stock <= 0:
                    price_by_store[st.id].stock = random.randint(20, 90)
            else:
                db.add(ProductPrice(
                    product_id=product.id,
                    store_id=st.id,
                    price=float(real_p),
                    stock=random.randint(20, 90)
                ))

    product.live_synced = True
    db.commit()
    db.refresh(product)
    return product


def get_or_create_category_id(db: Session, category_name: str) -> int:
    cat_clean = (category_name or "Groceries").strip()
    all_cats = db.query(Category).all()
    if not all_cats:
        new_c = Category(name=cat_clean)
        db.add(new_c)
        db.commit()
        db.refresh(new_c)
        return new_c.id

    low = cat_clean.lower()
    alias_target = "Groceries"
    if any(k in low for k in ["dairy", "milk", "paneer", "butter", "cheese", "curd", "dahi", "ghee"]):
        alias_target = "Dairy"
    elif any(k in low for k in ["bakery", "bread", "bun", "cake", "rusk"]):
        alias_target = "Bakery"
    elif any(k in low for k in ["beverage", "drink", "tea", "chai", "coffee", "juice", "cola"]):
        alias_target = "Beverages"
    elif any(k in low for k in ["snack", "biscuit", "cookie", "noodle", "chips", "namkeen"]):
        alias_target = "Snacks"

    for c in all_cats:
        if c.name.lower() == alias_target.lower() or c.name.lower() == low:
            return c.id

    return all_cats[0].id


def upsert_google_discovered_item(db: Session, item_dict: dict) -> Optional[Product]:
    c_name = str(item_dict.get("name") or "").strip()
    if not is_valid_product_name(c_name):
        return None

    c_brand = str(item_dict.get("brand") or "Fresh").strip()
    c_unit = str(item_dict.get("unit") or "500 g").strip()
    c_cat = str(item_dict.get("category") or "Groceries").strip()
    base_price = float(item_dict.get("base_price") or 0)

    existing = db.query(Product).filter(Product.name.ilike(c_name)).first()
    if not existing:
        existing = Product(
            name=c_name,
            brand=c_brand,
            unit=c_unit,
            category_id=get_or_create_category_id(db, c_cat),
            live_synced=False
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)

    # Fetch photo & category-accurate specs
    off_data = fetch_openfoodfacts_data(existing.name, existing.brand)
    if not existing.image:
        existing.image = (
            off_data.get("image")
            or fetch_bing_product_image(existing.name, existing.brand, existing.unit)
            or fetch_wikimedia_image(existing.name)
        )

    specs = get_realistic_specs(existing.name, existing.brand, existing.unit, off_data)
    existing.description = specs["about"]
    existing.shelf_life = specs["shelf_life"]
    existing.ingredients = specs["ingredients"]
    existing.storage_instructions = specs["storage_instructions"]
    existing.country_of_origin = specs["country_of_origin"]

    if base_price > 0:
        stores = db.query(Store).all()
        existing_prices = {
            pp.store_id: pp
            for pp in db.query(ProductPrice).filter(ProductPrice.product_id == existing.id).all()
        }
        for st in stores:
            real_p = match_store_price(st.name, {}, base_price)
            if st.id in existing_prices:
                existing_prices[st.id].price = float(real_p)
            else:
                db.add(ProductPrice(
                    product_id=existing.id,
                    store_id=st.id,
                    price=float(real_p),
                    stock=random.randint(25, 90)
                ))
        existing.live_synced = True
        db.commit()
        db.refresh(existing)
        return existing

    return sync_single_product_live(db, existing, force=True)


def discover_products_from_google(db: Session, query_text: str) -> List[Product]:
    ensure_product_columns(db)
    if not is_valid_product_name(query_text):
        return []

    api_key = os.getenv("GEMINI_API_KEY")
    candidates = []

    if api_key:
        prompt = (
            f"Search Google for real Indian retail products matching: '{query_text}'.\n"
            "Return up to 3 real, specific Indian products with their exact brand, pack unit, category, and current INR price.\n"
            "Respond ONLY with valid JSON:\n"
            '{"products": [{"name": "Fortune Besan", "brand": "Fortune", "unit": "500 g", "category": "Groceries", "base_price": 58}]}'
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.1}
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=14) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = parse_json_block(raw_text)
                if parsed and isinstance(parsed.get("products"), list):
                    candidates = parsed["products"]
        except Exception as e:
            print("Gemini discovery fallback:", e)

    if not candidates:
        unit_match = re.search(r"(\d+\s*(?:g|gm|kg|ml|l|ltr))", query_text, re.IGNORECASE)
        unit_str = unit_match.group(1) if unit_match else "500 g"
        clean_name = re.sub(r"\b\d+\s*(?:g|gm|kg|ml|l|ltr)\b", "", query_text, flags=re.IGNORECASE).strip().title()
        words = clean_name.split()
        brand_guess = words[0] if len(words) > 1 else "Fresh"
        candidates = [{
            "name": clean_name,
            "brand": brand_guess,
            "unit": unit_str,
            "category": "Groceries"
        }]

    saved_list = []
    for cand in candidates[:3]:
        prod = upsert_google_discovered_item(db, cand)
        if prod:
            saved_list.append(prod)

    return saved_list