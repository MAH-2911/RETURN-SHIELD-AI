from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.cv.evidence import ensure_catalog_reference_image
from app.database.mongodb import get_database, serialize_doc
from app.schemas.domain import ProductCreate

router = APIRouter(prefix="/products", tags=["Products"])


@router.get("")
def list_products(
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    docs = list(db["products"].find().sort("sku", 1))
    return {"items": [serialize_doc(d) for d in docs], "total": len(docs)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    doc = payload.model_dump()
    try:
        res = db["products"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"SKU '{payload.sku}' already exists.")
    settings = get_settings()
    ensure_catalog_reference_image(Path(settings.CATALOG_IMG_DIR), payload.sku, payload.name, payload.expected_ocr_tokens)
    return serialize_doc(db["products"].find_one({"_id": res.inserted_id}))


@router.get("/{sku}/reference-image")
def get_product_reference_image(
    sku: str,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    prod = db["products"].find_one({"sku": sku})
    name = (prod or {}).get("name", sku)
    tokens = (prod or {}).get("expected_ocr_tokens", [])
    settings = get_settings()
    ref_path = ensure_catalog_reference_image(Path(settings.CATALOG_IMG_DIR), sku, name, tokens)
    return FileResponse(ref_path, media_type="image/png", filename=f"{sku}_ref.png")
