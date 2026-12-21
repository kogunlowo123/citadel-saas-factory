"""Order management API routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.middleware.auth import get_current_user
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.models.user import User

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderItemCreate(BaseModel):
    product_id: UUID
    quantity: int = 1


class OrderCreate(BaseModel):
    items: list[OrderItemCreate]


class OrderItemResponse(BaseModel):
    id: UUID
    product_id: UUID
    price: float
    quantity: int

    model_config = {"from_attributes": True}


class OrderResponse(BaseModel):
    """An order as returned to its owner.

    The ORM objects are not returned directly: ``Order.items`` and
    ``OrderItem.order`` reference each other, which cannot be serialised.
    """

    id: UUID
    user_id: UUID
    total: float
    status: OrderStatus
    created_at: datetime | None = None
    items: list[OrderItemResponse] = []

    model_config = {"from_attributes": True}


@router.post("", response_model=OrderResponse)
async def create_order(
    order_data: OrderCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new order."""
    total = 0.0
    order_items = []
    for item in order_data.items:
        product = await db.get(Product, item.product_id)
        if not product or not product.is_active:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        total += product.price * item.quantity
        order_items.append(
            OrderItem(product_id=product.id, price=product.price, quantity=item.quantity)
        )
    order = Order(user_id=user.id, total=total, status=OrderStatus.pending)
    order.items = order_items
    db.add(order)
    await db.commit()
    await db.refresh(order)
    return order


@router.get("", response_model=list[OrderResponse])
async def list_orders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """List current user's orders."""
    result = await db.execute(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    )
    return result.scalars().all()


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Get order detail with download links."""
    order = await db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order
