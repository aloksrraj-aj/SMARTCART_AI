from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database.connection import engine
from app.database.connection import engine, SessionLocal
from app.utils.google_product_sync import ensure_product_columns
from app.database.base import Base

from app.models.user import User
from app.models.store import Store
from app.models.category import Category
from app.models.product import Product
from app.models.product_price import ProductPrice
from app.models.order import Order
from app.models.order_item import OrderItem

from app.api.user import router as user_router
from app.api.store import router as store_router
from app.api.category import router as category_router
from app.api.product import router as product_router
from app.api.product_price import router as product_price_router
from app.api.compare import router as compare_router
from app.api.cart import router as cart_router
from app.api.search import router as search_router
from app.api.order import router as order_router
from app.api.payment import router as payment_router
from app.api.ai_assistant import router as ai_router

Base.metadata.create_all(bind=engine)
_init_db = SessionLocal()
try:
    ensure_product_columns(_init_db)
finally:
    _init_db.close()

app = FastAPI(
    title="Bhaia API",
    description="Quick Commerce Price Comparison Platform",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://bhaia.vercel.app",
        "https://smartcartai-grocery.vercel.app",
        "https://localhost",
        "http://localhost",
        "capacitor://localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(user_router)
app.include_router(store_router)
app.include_router(category_router)
app.include_router(product_router)
app.include_router(product_price_router)
app.include_router(compare_router)
app.include_router(cart_router)
app.include_router(search_router)
app.include_router(order_router)
app.include_router(payment_router)
app.include_router(ai_router)

@app.get("/")
def home():
    return {
        "message": "Welcome to Digilocal API",
        "status": "Running Successfully"
    }
