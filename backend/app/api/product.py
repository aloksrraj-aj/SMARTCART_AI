from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.store import Store
from app.schemas.product import ProductCreate
from app.utils.google_product_sync import ensure_product_columns, sync_single_product_live

router = APIRouter(
    prefix="/products",
    tags=["Products"]
)


@router.post("/")
def create_product(
    product: ProductCreate,
    db: Session = Depends(get_db)
):
    ensure_product_columns(db)
    new_product = Product(
        name=product.name,
        brand=product.brand,
        image=product.image,
        unit=product.unit,
        category_id=product.category_id
    )

    db.add(new_product)
    db.commit()
    db.refresh(new_product)

    return {
        "message": "Product created successfully",
        "product": new_product
    }


@router.get("/")
def get_products(
    db: Session = Depends(get_db)
):
    ensure_product_columns(db)
    return db.query(Product).order_by(Product.id).all()


@router.get("/{product_id}")
def get_product(
    product_id: int,
    refresh: bool = Query(False),
    db: Session = Depends(get_db)
):
    ensure_product_columns(db)
    product = (
        db.query(Product)
        .filter(Product.id == product_id)
        .first()
    )

    if not product:
        return {
            "message": "Product not found"
        }

    # Automatically fetch actual prices, real photo, expiry/shelf-life & product specs from Google
    product = sync_single_product_live(db, product, force=refresh)

    prices = (
        db.query(ProductPrice)
        .filter(ProductPrice.product_id == product_id)
        .order_by(ProductPrice.price)
        .all()
    )

    stores = []

    for item in prices:
        store = (
            db.query(Store)
            .filter(Store.id == item.store_id)
            .first()
        )
        if store:
            stores.append({
                "store_id": store.id,
                "store": store.name,
                "price": item.price,
                "stock": item.stock
            })

    return {
        "id": product.id,
        "name": product.name,
        "brand": product.brand,
        "unit": product.unit,
        "image": product.image,
        "category_id": product.category_id,
        "description": product.description,
        "shelf_life": product.shelf_life,
        "ingredients": product.ingredients,
        "storage_instructions": product.storage_instructions,
        "country_of_origin": product.country_of_origin,
        "live_synced": product.live_synced,
        "stores": stores
    }