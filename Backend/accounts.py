"""Account details and customer wallet history."""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from cafequick_db import Role, Strike, Wallet, WalletTransaction


def make_accounts_router(get_db, current_user) -> APIRouter:
    router = APIRouter()

    @router.get("/me")
    def me(user=Depends(current_user), db: Session = Depends(get_db)):
        wallet = None
        if user.role == Role.customer:
            wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id))
        # NEW: strikes in the last 30 days (FR-09 counts the same window), shown in the customer UI
        strikes = db.scalar(select(func.count(Strike.id)).where(
            Strike.user_id == user.id, Strike.time >= datetime.now() - timedelta(days=30)))
        return {"id": user.id, "name": user.name, "email": user.email, "role": user.role.value,
                "balance": wallet.balance if wallet else 0,
                "blocked_until": user.blocked_until.isoformat() if user.blocked_until else None,
                "strikes_30d": strikes or 0}          # NEW key

    @router.get("/wallet/history")
    def wallet_history(user=Depends(current_user), db: Session = Depends(get_db)):
        if user.role != Role.customer:
            raise HTTPException(403, "Wallets are for customers")
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id))
        if not wallet:
            return {"balance": 0, "transactions": []}
        rows = db.scalars(select(WalletTransaction).where(WalletTransaction.wallet_id == wallet.id)
                          .order_by(WalletTransaction.id.desc()).limit(30)).all()
        return {"balance": wallet.balance,
                "transactions": [{"amount": t.amount, "kind": t.kind.value, "reference": t.reference,
                                  "time": t.time.isoformat()} for t in rows]}

    return router
