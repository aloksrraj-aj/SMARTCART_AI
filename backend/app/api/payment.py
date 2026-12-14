import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.models.user import User
from app.utils.auth import get_current_user

router = APIRouter(
    prefix="/payment",
    tags=["Payment"]
)


class CreateOrderRequest(BaseModel):
    amount: float
    store_name: Optional[str] = "SmartCart AI"


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@router.post("/create-order")
def create_razorpay_order(
    payload: CreateOrderRequest,
    current_user: User = Depends(get_current_user)
):
    key_id = os.getenv("RAZORPAY_KEY_ID")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET")

    if not key_id or not key_secret:
        raise HTTPException(
            status_code=500,
            detail="Razorpay keys are not configured on Render yet."
        )

    if payload.amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Invalid payment amount"
        )

    amount_paise = int(round(payload.amount * 100))

    order_data = {
        "amount": amount_paise,
        "currency": "INR",
        "receipt": f"smartcart_{current_user.id}_{int(time.time())}",
        "notes": {
            "store": payload.store_name or "SmartCart AI",
            "user_email": current_user.email
        }
    }

    auth_str = f"{key_id}:{key_secret}".encode("utf-8")
    auth_header = base64.b64encode(auth_str).decode("utf-8")

    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=json.dumps(order_data).encode("utf-8"),
        headers={
            "Authorization": f"Basic {auth_header}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            razorpay_order = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")
        print("Razorpay HTTP Error:", e.code, err_body)
        raise HTTPException(
            status_code=502,
            detail="Failed to create Razorpay order. Check your Razorpay Test Keys."
        )
    except Exception as e:
        print("Razorpay Error:", e)
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to Razorpay right now."
        )

    return {
        "order_id": razorpay_order["id"],
        "amount": razorpay_order["amount"],
        "currency": razorpay_order["currency"],
        "key_id": key_id,
        "user": {
            "name": current_user.full_name,
            "email": current_user.email,
            "contact": current_user.phone or ""
        }
    }


@router.post("/verify")
def verify_razorpay_payment(
    payload: VerifyPaymentRequest,
    current_user: User = Depends(get_current_user)
):
    key_secret = os.getenv("RAZORPAY_KEY_SECRET")

    if not key_secret:
        raise HTTPException(
            status_code=500,
            detail="Razorpay secret key is not configured."
        )

    message = f"{payload.razorpay_order_id}|{payload.razorpay_payment_id}".encode("utf-8")
    expected_signature = hmac.new(
        key_secret.encode("utf-8"),
        message,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, payload.razorpay_signature):
        raise HTTPException(
            status_code=400,
            detail="Payment verification failed (invalid signature)."
        )
    return {
        "status": "verified",
        "message": "Payment verified successfully",
        "payment_id": payload.razorpay_payment_id
    }