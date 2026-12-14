import json
import os
import random
import time
import urllib.error
import urllib.request
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.schemas.login import LoginRequest
from app.schemas.update_user import UpdateUser
from app.schemas.change_password import ChangePassword
from app.schemas.user import UserCreate

from app.database.connection import get_db
from app.models.user import User

from app.utils.security import (
    hash_password,
    verify_password,
    create_access_token
)
from app.utils.auth import get_current_user

router = APIRouter()

# In-memory OTP store: { email: { "otp": "123456", "expires_at": float, "purpose": str } }
OTP_STORE = {}
OTP_EXPIRY_SECONDS = 600  # 10 minutes


class SendOTPRequest(BaseModel):
    email: str
    purpose: Optional[str] = "forgot_password"  # "forgot_password" or "signup"


class VerifyOTPRequest(BaseModel):
    email: str
    otp: str


class ResetPasswordRequest(BaseModel):
    email: str
    otp: str
    new_password: str


def send_otp_email(to_email: str, otp: str, purpose: str) -> bool:
    api_key = os.getenv("BREVO_API_KEY")
    sender_email = os.getenv("BREVO_SENDER_EMAIL")

    if not api_key or not sender_email:
        print("Brevo Config Missing: BREVO_API_KEY or BREVO_SENDER_EMAIL not set")
        return False

    subject = (
        "SmartCart AI - Password Reset OTP"
        if purpose == "forgot_password"
        else "SmartCart AI - Verify Your Email OTP"
    )
    body = (
        f"Hello,\n\n"
        f"Your SmartCart AI verification code is: {otp}\n\n"
        f"This OTP is valid for 10 minutes. Please do not share it with anyone.\n\n"
        f"- SmartCart AI Team"
    )

    payload = {
        "sender": {
            "name": "SmartCart AI",
            "email": sender_email
        },
        "to": [
            {"email": to_email}
        ],
        "subject": subject,
        "textContent": body
    }

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError as e:
        print("Brevo HTTP Error:", e.code, e.read().decode("utf-8", errors="ignore"))
        return False
    except Exception as e:
        print("Brevo Email Error:", e)
        return False


@router.post("/send-otp")
def send_otp(payload: SendOTPRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    purpose = (payload.purpose or "forgot_password").strip().lower()

    existing_user = db.query(User).filter(User.email == email).first()

    if purpose == "forgot_password" and not existing_user:
        raise HTTPException(
            status_code=404,
            detail="No account found with this email"
        )

    if purpose == "signup" and existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    otp = str(random.randint(100000, 999999))
    OTP_STORE[email] = {
        "otp": otp,
        "expires_at": time.time() + OTP_EXPIRY_SECONDS,
        "purpose": purpose,
        "verified": False
    }

    email_sent = send_otp_email(email, otp, purpose)

    if email_sent:
        return {
            "message": "OTP sent to your email address",
            "email_sent": True
        }

    return {
        "message": "OTP generated (Demo mode - check Brevo keys on Render)",
        "email_sent": False,
        "demo_otp": otp
    }


@router.post("/verify-otp")
def verify_otp(payload: VerifyOTPRequest):
    email = payload.email.strip().lower()
    record = OTP_STORE.get(email)

    if not record:
        raise HTTPException(status_code=400, detail="No OTP requested for this email")

    if time.time() > record["expires_at"]:
        OTP_STORE.pop(email, None)
        raise HTTPException(status_code=400, detail="OTP has expired. Please request a new one.")

    if record["otp"] != payload.otp.strip():
        raise HTTPException(status_code=400, detail="Invalid OTP")

    record["verified"] = True
    return {"message": "OTP verified successfully"}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    record = OTP_STORE.get(email)

    if not record:
        raise HTTPException(status_code=400, detail="Please request an OTP first")

    if time.time() > record["expires_at"]:
        OTP_STORE.pop(email, None)
        raise HTTPException(status_code=400, detail="OTP has expired. Please request a new one.")

    if record["otp"] != payload.otp.strip():
        raise HTTPException(status_code=400, detail="Invalid OTP")

    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if len(payload.new_password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    user.password = hash_password(payload.new_password)
    db.commit()

    OTP_STORE.pop(email, None)

    return {"message": "Password reset successfully. You can now login."}


@router.post("/signup")
def signup(user: UserCreate, db: Session = Depends(get_db)):
    email = user.email.strip().lower()

    existing_email = db.query(User).filter(User.email == email).first()
    if existing_email:
        return {"message": "Email already registered"}

    existing_phone = db.query(User).filter(User.phone == user.phone).first()
    if existing_phone:
        return {"message": "Phone number already registered"}

    new_user = User(
        full_name=user.full_name,
        email=email,
        phone=user.phone,
        password=hash_password(user.password)
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    OTP_STORE.pop(email, None)

    return {"message": "User registered successfully"}


@router.post("/login")
def login(
    user: LoginRequest,
    db: Session = Depends(get_db)
):
    email = user.email.strip().lower()

    existing_user = db.query(User).filter(User.email == email).first()

    if not existing_user or not verify_password(user.password, existing_user.password):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = create_access_token(
        {
            "user_id": existing_user.id,
            "email": existing_user.email
        }
    )

    return {
        "access_token": token,
        "token_type": "bearer"
    }


@router.get("/me")
def get_profile(
    current_user: User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "phone": current_user.phone
    }


@router.put("/me")
def update_profile(
    user: UpdateUser,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    email_exists = (
        db.query(User)
        .filter(
            User.email == user.email,
            User.id != current_user.id
        )
        .first()
    )

    if email_exists:
        return {"message": "Email already exists"}

    phone_exists = (
        db.query(User)
        .filter(
            User.phone == user.phone,
            User.id != current_user.id
        )
        .first()
    )

    if phone_exists:
        return {"message": "Phone number already exists"}

    current_user.full_name = user.full_name
    current_user.email = user.email
    current_user.phone = user.phone

    db.commit()
    db.refresh(current_user)

    return {
        "message": "Profile updated successfully",
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "phone": current_user.phone
        }
    }


@router.put("/change-password")
def change_password(
    passwords: ChangePassword,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not verify_password(passwords.old_password, current_user.password):
        return {"message": "Old password is incorrect"}

    current_user.password = hash_password(passwords.new_password)
    db.commit()

    return {"message": "Password changed successfully"}