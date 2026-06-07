"""
AquaShop — FastAPI + PostgreSQL/SQLite
Railway deployment
"""

import os
import math
import uuid
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Query, HTTPException, Request, Response, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

# ── Lifespan — безпечний старт ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from db.database import engine, Base
        Base.metadata.create_all(bind=engine)
        log.info("✓ Database tables created")
    except Exception as e:
        log.error(f"DB init error: {e}")
        # Не падаємо — healthcheck поверне 200, щоб Railway не вбивав сервіс
    yield

app = FastAPI(title="AquaShop API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static files ───────────────────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", include_in_schema=False)
async def root():
    return FileResponse("static/index.html")

# ── Health check — завжди 200 ─────────────────────────────────────────────
@app.get("/api/health")
def health():
    try:
        from db.database import engine
        with engine.connect() as conn:
            conn.execute(__import__('sqlalchemy').text("SELECT 1"))
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {e}"
    return {"status": "ok", "db": db_status}

# ── DB dependency ─────────────────────────────────────────────────────────
def get_db():
    from db.database import SessionLocal
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ── Session helper ────────────────────────────────────────────────────────
def get_session_id(request: Request, response: Response) -> str:
    sid = request.cookies.get("session_id")
    if not sid:
        sid = str(uuid.uuid4())
        response.set_cookie("session_id", sid, samesite="lax", max_age=86400 * 30)
    return sid

# ── Stats ─────────────────────────────────────────────────────────────────
@app.get("/api/stats")
def stats(db: Session = Depends(get_db)):
    from db.models import Product, Category
    total    = db.query(func.count(Product.id)).scalar() or 0
    avail    = db.query(func.count(Product.id)).filter(Product.availability == "true").scalar() or 0
    preorder = db.query(func.count(Product.id)).filter(Product.availability == "preorder").scalar() or 0
    cats     = db.query(func.count(Category.id)).scalar() or 0
    vendors  = db.query(func.count(func.distinct(Product.vendor))).filter(Product.vendor != "").scalar() or 0
    price    = db.query(func.min(Product.price), func.max(Product.price), func.avg(Product.price))\
                 .filter(Product.price > 0).one()
    return {
        "total_products": total,
        "available":      avail,
        "preorder":       preorder,
        "categories":     cats,
        "vendors":        vendors,
        "price_min":      round(price[0] or 0, 2),
        "price_max":      round(price[1] or 0, 2),
        "price_avg":      round(price[2] or 0, 2),
    }

# ── Categories ────────────────────────────────────────────────────────────
def build_tree(cats, parent_id=None):
    result = []
    for c in cats:
        if c.parent_id == parent_id:
            node = {
                "id": c.id, "name": c.name,
                "depth": c.depth, "parent_id": c.parent_id,
                "children": build_tree(cats, c.id)
            }
            result.append(node)
    return result

@app.get("/api/categories")
def categories(db: Session = Depends(get_db)):
    from db.models import Category
    all_cats = db.query(Category).order_by(Category.depth, Category.sort_order).all()
    # Знаходимо кореневі (parent_id яких немає серед id)
    all_ids = {c.id for c in all_cats}
    roots   = {c.parent_id for c in all_cats if c.parent_id not in all_ids}
    root_id = list(roots)[0] if roots else None
    return build_tree(all_cats, root_id)

# ── Vendors ───────────────────────────────────────────────────────────────
@app.get("/api/vendors")
def vendors(db: Session = Depends(get_db)):
    from db.models import Product
    rows = db.query(Product.vendor, func.count(Product.id).label("cnt"))\
             .filter(Product.vendor != "")\
             .group_by(Product.vendor)\
             .order_by(func.count(Product.id).desc()).all()
    return [{"vendor": r.vendor, "cnt": r.cnt} for r in rows]

# ── Products ──────────────────────────────────────────────────────────────
def get_descendant_ids(db: Session, category_id: str) -> list:
    from db.models import Category
    all_cats = db.query(Category.id, Category.parent_id).all()
    children = {}
    for cid, pid in all_cats:
        children.setdefault(pid, []).append(cid)
    result, stack = [], [category_id]
    while stack:
        cid = stack.pop()
        result.append(cid)
        stack.extend(children.get(cid, []))
    return result

def product_to_dict(p) -> dict:
    return {
        "id": p.id, "sku": p.sku, "name": p.name,
        "description": p.description, "price": p.price,
        "currency": p.currency, "category_id": p.category_id,
        "vendor": p.vendor, "country": p.country,
        "availability": p.availability, "url": p.url,
    }

@app.get("/api/products")
def products(
    db:           Session = Depends(get_db),
    page:         int     = Query(1, ge=1),
    per_page:     int     = Query(24, ge=1, le=100),
    category_id:  Optional[str]   = None,
    availability: Optional[str]   = None,
    vendor:       Optional[str]   = None,
    price_min:    Optional[float] = None,
    price_max:    Optional[float] = None,
    q:            Optional[str]   = None,
    sort:         str             = "default",
):
    from db.models import Product, ProductImage, Category

    query = db.query(Product)

    if category_id:
        desc_ids = get_descendant_ids(db, category_id)
        query = query.filter(Product.category_id.in_(desc_ids))
    if availability:
        query = query.filter(Product.availability == availability)
    if vendor:
        vlist = [v.strip() for v in vendor.split(",") if v.strip()]
        query = query.filter(Product.vendor.in_(vlist))
    if price_min is not None:
        query = query.filter(Product.price >= price_min)
    if price_max is not None:
        query = query.filter(Product.price <= price_max)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(
            Product.name.ilike(like),
            Product.vendor.ilike(like),
            Product.description.ilike(like),
        ))

    sort_map = {
        "price_asc":  Product.price.asc(),
        "price_desc": Product.price.desc(),
        "name_asc":   Product.name.asc(),
        "name_desc":  Product.name.desc(),
        "default":    Product.id.asc(),
    }
    query = query.order_by(sort_map.get(sort, Product.id.asc()))

    total = query.count()
    pages = math.ceil(total / per_page) if per_page else 1
    items = query.offset((page - 1) * per_page).limit(per_page).all()

    result = []
    for p in items:
        img = db.query(ProductImage.url)\
                .filter(ProductImage.product_id == p.id)\
                .order_by(ProductImage.sort_order).first()
        cat = db.query(Category.name).filter(Category.id == p.category_id).scalar()
        d = product_to_dict(p)
        d["image"]         = img.url if img else None
        d["category_name"] = cat
        result.append(d)

    return {"items": result, "total": total, "page": page, "per_page": per_page, "pages": pages}


@app.get("/api/products/{product_id}")
def product_detail(product_id: str, db: Session = Depends(get_db)):
    from db.models import Product, ProductImage, ProductParam, Category

    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(404, "Product not found")

    images = db.query(ProductImage)\
               .filter(ProductImage.product_id == product_id)\
               .order_by(ProductImage.sort_order).all()
    params = db.query(ProductParam)\
               .filter(ProductParam.product_id == product_id).all()
    cat = db.query(Category.name).filter(Category.id == p.category_id).scalar()

    d = product_to_dict(p)
    d["category_name"] = cat
    d["images"]  = [i.url for i in images]
    d["params"]  = [{"name": x.name, "value": x.value} for x in params]
    return d

# ── Cart ──────────────────────────────────────────────────────────────────
class CartItem(BaseModel):
    product_id: str
    quantity:   int = 1

def cart_data(db: Session, sid: str) -> dict:
    from db.models import Cart, Product, ProductImage
    rows  = db.query(Cart).filter_by(session_id=sid).all()
    items = []
    for r in rows:
        p = db.query(Product).filter_by(id=r.product_id).first()
        if not p:
            continue
        img = db.query(ProductImage.url).filter_by(product_id=p.id)\
                .order_by(ProductImage.sort_order).first()
        items.append({
            "id": r.id, "product_id": p.id, "name": p.name,
            "price": p.price, "quantity": r.quantity,
            "availability": p.availability,
            "image": img.url if img else None,
        })
    return {"items": items, "total": round(sum(i["price"]*i["quantity"] for i in items), 2), "count": len(items)}

@app.get("/api/cart")
def cart_get(request: Request, response: Response, db: Session = Depends(get_db)):
    return cart_data(db, get_session_id(request, response))

@app.post("/api/cart")
def cart_add(item: CartItem, request: Request, response: Response, db: Session = Depends(get_db)):
    from db.models import Cart
    sid = get_session_id(request, response)
    existing = db.query(Cart).filter_by(session_id=sid, product_id=item.product_id).first()
    if existing:
        existing.quantity += item.quantity
    else:
        db.add(Cart(session_id=sid, product_id=item.product_id, quantity=item.quantity))
    db.commit()
    return cart_data(db, sid)

@app.put("/api/cart")
def cart_update(item: CartItem, request: Request, response: Response, db: Session = Depends(get_db)):
    from db.models import Cart
    sid = get_session_id(request, response)
    row = db.query(Cart).filter_by(session_id=sid, product_id=item.product_id).first()
    if row:
        if item.quantity <= 0:
            db.delete(row)
        else:
            row.quantity = item.quantity
        db.commit()
    return cart_data(db, sid)

@app.delete("/api/cart")
def cart_clear(request: Request, response: Response, db: Session = Depends(get_db)):
    from db.models import Cart
    sid = get_session_id(request, response)
    db.query(Cart).filter_by(session_id=sid).delete()
    db.commit()
    return {"message": "Cart cleared"}

# ── Orders ────────────────────────────────────────────────────────────────
class OrderForm(BaseModel):
    name:    str
    phone:   str
    email:   Optional[str] = None
    address: Optional[str] = None
    comment: Optional[str] = None

@app.post("/api/orders", status_code=201)
def order_create(form: OrderForm, request: Request, response: Response, db: Session = Depends(get_db)):
    from db.models import Order, OrderItem, Cart
    sid  = get_session_id(request, response)
    data = cart_data(db, sid)
    if not data["items"]:
        raise HTTPException(400, "Cart is empty")

    order = Order(
        session_id=sid, name=form.name, phone=form.phone,
        email=form.email, address=form.address,
        comment=form.comment, total=data["total"]
    )
    db.add(order)
    db.flush()

    for item in data["items"]:
        db.add(OrderItem(
            order_id=order.id, product_id=item["product_id"],
            name=item["name"], price=item["price"], quantity=item["quantity"]
        ))

    db.query(Cart).filter_by(session_id=sid).delete()
    db.commit()

    items = db.query(OrderItem).filter_by(order_id=order.id).all()
    return {
        "id": order.id, "name": order.name, "phone": order.phone,
        "total": order.total, "status": order.status,
        "created_at": str(order.created_at),
        "items": [{"name": i.name, "price": i.price, "quantity": i.quantity} for i in items],
    }

@app.get("/api/orders/{order_id}")
def order_detail(order_id: int, db: Session = Depends(get_db)):
    from db.models import Order, OrderItem
    order = db.query(Order).filter_by(id=order_id).first()
    if not order:
        raise HTTPException(404, "Order not found")
    items = db.query(OrderItem).filter_by(order_id=order_id).all()
    return {
        "id": order.id, "name": order.name, "phone": order.phone,
        "email": order.email, "address": order.address,
        "total": order.total, "status": order.status,
        "created_at": str(order.created_at),
        "items": [{"name": i.name, "price": i.price, "quantity": i.quantity} for i in items],
    }
