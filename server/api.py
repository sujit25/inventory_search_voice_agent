"""REST backend (inventory, orders, tickets, lost sales) over the SQLite store. Open /docs for Swagger.

Set BACKEND_API_KEY to require an X-API-Key header on all /api/v1 routes (leave empty for local demos).
"""
import os
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from . import db


def _auth(x_api_key: Optional[str] = Header(default=None)):
    key = os.getenv("BACKEND_API_KEY")
    if key and x_api_key != key:
        raise HTTPException(401, "Invalid or missing X-API-Key")


router = APIRouter(prefix="/api/v1", tags=["backend"], dependencies=[Depends(_auth)])


class ReservationIn(BaseModel):
    sku: str
    qty: int = Field(1, ge=1)
    location: str
    delivery_date: str
    delivery_slot: str
    customer: str = ""


class TransferIn(BaseModel):
    sku: str
    qty: int = Field(1, ge=1)
    from_location: str
    to_location: str


class TicketIn(BaseModel):
    category: str
    description: str
    sku: str = ""
    priority: str = "normal"


class LostSaleIn(BaseModel):
    sku: str = ""
    reason: str
    qty: int = Field(1, ge=1)
    note: str = ""


def _public(p):
    return {k: v for k, v in p.items() if k != "cost"}  # cost and margin are internal


@router.get("/locations")
def locations():
    return list(db.locations().values())


@router.get("/products")
def products(q: str = "", category: str = ""):
    out = [_public(p) for p in db.products()]
    if category:
        out = [p for p in out if p["category"] == category]
    if q:
        out = [p for p in out if q.lower() in p["name"].lower() or q.lower() in p["sku"].lower()]
    return out


@router.get("/products/{sku}")
def product(sku: str):
    p = db.product(sku)
    if not p:
        raise HTTPException(404, "Unknown SKU")
    return _public(p)


@router.get("/stock/{sku}")
def stock(sku: str):
    if not db.product(sku):
        raise HTTPException(404, "Unknown SKU")
    return dict(sku=sku, available=db.stock_by_location(sku))


@router.post("/reservations", status_code=201)
def reserve(b: ReservationIn):
    if not db.product(b.sku) or b.location not in db.locations():
        raise HTTPException(404, "Unknown SKU or location")
    rid = db.create_reservation(b.sku, b.qty, b.location, b.delivery_date, b.delivery_slot, b.customer)
    if not rid:
        raise HTTPException(409, "Not enough available stock")
    return dict(id=rid)


@router.get("/reservations")
def reservations():
    return db.list_reservations()


@router.post("/transfers", status_code=201)
def transfer(b: TransferIn):
    locs = db.locations()
    if not db.product(b.sku) or b.from_location not in locs or b.to_location not in locs:
        raise HTTPException(404, "Unknown SKU or location")
    tid = db.create_transfer(b.sku, b.qty, b.from_location, b.to_location)
    if not tid:
        raise HTTPException(409, "Not enough available stock")
    return dict(id=tid)


@router.get("/transfers")
def transfers():
    return db.list_transfers()


@router.post("/tickets", status_code=201)
def ticket(b: TicketIn):
    return dict(id=db.create_ticket(b.category, b.description, b.sku, b.priority))


@router.get("/tickets")
def tickets():
    return db.list_tickets()


@router.post("/lost-sales", status_code=201)
def lost_sale(b: LostSaleIn):
    return dict(id=db.add_lost_sale(b.sku, b.reason, b.qty, b.note))


@router.get("/lost-sales")
def lost_sales():
    return db.list_lost_sales()


class StockIn(BaseModel):
    on_hand: int = Field(..., ge=0)


class ProductIn(BaseModel):
    sku: str
    name: str
    category: str
    price: float = Field(..., gt=0)
    mrp: float = Field(..., gt=0)
    attrs: dict = {}


@router.get("/inventory")
def inventory():
    return dict(locations=list(db.locations().values()), products=db.inventory())


@router.put("/stock/{sku}/{location}")
def set_stock(sku: str, location: str, b: StockIn):
    if not db.product(sku) or location not in db.locations():
        raise HTTPException(404, "Unknown SKU or location")
    r = db.set_stock(sku, location, b.on_hand)
    if r is None:
        raise HTTPException(409, "On-hand cannot be below units already reserved")
    return r


@router.post("/products", status_code=201)
def add_product(b: ProductIn):
    if not db.add_product(b.sku.strip().upper(), b.name.strip(), b.category.strip().lower(), b.price, b.mrp, 0, b.attrs):
        raise HTTPException(409, "SKU already exists")
    return dict(sku=b.sku.strip().upper())
