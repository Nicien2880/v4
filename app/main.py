from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from . import crud, schemas
from .database import Base, engine, get_db
from .settings import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

Base.metadata.create_all(bind=engine)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

EXCEL_COLUMNS = [
    "product_name", "license_type", "category", "target_system", "owner_name", "vendor_name",
    "start_date", "end_date", "warning_days", "contract_number", "document_url",
    "cost", "currency", "auto_renew", "source", "comment",
]

EXCEL_LABELS = {
    "product_name": "Продукт", "license_type": "Тип лицензии", "category": "Категория",
    "target_system": "Система / сервер", "owner_name": "Ответственный", "vendor_name": "Поставщик",
    "start_date": "Дата начала", "end_date": "Дата окончания", "warning_days": "Предупреждать за дней",
    "contract_number": "Договор / номер", "document_url": "Ссылка на документ",
    "cost": "Стоимость", "currency": "Валюта", "auto_renew": "Автопродление",
    "source": "Источник", "comment": "Комментарий",
}

CATEGORIES = ["software", "ssl", "domain", "support", "contract", "subscription", "hardware", "other"]
SOURCES = ["manual", "excel", "api", "auto", "zabbix", "other"]


def parse_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip()[:10])


def parse_decimal(value) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except InvalidOperation:
        return None


def parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "да", "истина"}


def build_payload_from_form(
    product_name: str, license_type: str, category: str, target_system: str, owner_name: str,
    vendor_name: str, start_date: str | None, end_date: str, warning_days: int,
    contract_number: str | None, document_url: str | None, cost: str | None, currency: str | None,
    auto_renew: bool, source: str, comment: str | None,
) -> schemas.LicenseCreate:
    parsed_end_date = parse_date(end_date)
    if parsed_end_date is None:
        raise HTTPException(status_code=400, detail="end_date is required")
    return schemas.LicenseCreate(
        product_name=product_name, license_type=license_type or "subscription", category=category or "software",
        target_system=target_system or "-", owner_name=owner_name or "-", vendor_name=vendor_name or "-",
        start_date=parse_date(start_date), end_date=parsed_end_date, warning_days=warning_days,
        contract_number=contract_number or None, document_url=document_url or None,
        cost=parse_decimal(cost), currency=currency or "RUB", auto_renew=auto_renew,
        source=source or "manual", comment=comment or None,
    )


def item_to_schema(item):
    return schemas.LicenseRead(**{**item.__dict__, "days_left": item.days_left(date.today())})


@app.on_event("startup")
def startup_seed() -> None:
    from .database import SessionLocal
    db = SessionLocal()
    try:
        crud.seed_demo_data(db)
    finally:
        db.close()


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request, q: str | None = None, status: str | None = None, owner: str | None = None,
    category: str | None = None, source: str | None = None, db: Session = Depends(get_db),
):
    items = crud.get_all_licenses(db, q=q, status=status, owner=owner, category=category, source=source)
    today = date.today()
    all_items = crud.get_all_licenses(db)
    stats = {
        "total": len(all_items), "expired": sum(1 for x in all_items if x.days_left(today) < 0),
        "expiring_30": sum(1 for x in all_items if 0 <= x.days_left(today) <= 30),
        "expiring_60": sum(1 for x in all_items if 0 <= x.days_left(today) <= 60),
        "auto": sum(1 for x in all_items if x.source in {"api", "auto", "zabbix"}),
    }
    return templates.TemplateResponse(
        request=request, name="index.html",
        context={
            "items": items, "stats": stats, "today": today, "app_name": settings.app_name,
            "filters": crud.get_filter_values(db), "selected": {"q": q or "", "status": status or "", "owner": owner or "", "category": category or "", "source": source or ""},
            "categories": CATEGORIES, "sources": SOURCES,
        },
    )


@app.get("/licenses/{license_id}", response_class=HTMLResponse)
def license_card(license_id: int, request: Request, db: Session = Depends(get_db)):
    item = crud.get_license(db, license_id)
    if item is None:
        raise HTTPException(status_code=404, detail="License not found")
    return templates.TemplateResponse(
        request=request, name="license_detail.html",
        context={"item": item, "today": date.today(), "app_name": settings.app_name, "categories": CATEGORIES, "sources": SOURCES},
    )


@app.get("/history", response_class=HTMLResponse)
def history_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request=request, name="history.html", context={"history": crud.get_recent_history(db), "app_name": settings.app_name})


@app.get("/api/licenses", response_model=list[schemas.LicenseRead])
def api_list_licenses(q: str | None = None, status: str | None = None, owner: str | None = None, category: str | None = None, source: str | None = None, db: Session = Depends(get_db)):
    return [item_to_schema(item) for item in crud.get_all_licenses(db, q, status, owner, category, source)]


@app.get("/api/licenses/{license_id}", response_model=schemas.LicenseRead)
def api_license(license_id: int, db: Session = Depends(get_db)):
    item = crud.get_license(db, license_id)
    if item is None:
        raise HTTPException(status_code=404, detail="License not found")
    return item_to_schema(item)


@app.get("/api/licenses/expiring", response_model=list[schemas.LicenseRead])
def api_expiring_licenses(days: int = 30, db: Session = Depends(get_db)):
    return [item_to_schema(item) for item in crud.get_expiring_licenses(db, days)]


@app.get("/api/monitoring/summary")
def api_monitoring_summary(db: Session = Depends(get_db)):
    return crud.get_monitoring_summary(db)


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_like_metrics(db: Session = Depends(get_db)):
    summary = crud.get_monitoring_summary(db)
    lines = [
        f'license_monitor_total {summary["total"]}',
        f'license_monitor_expired {summary["expired"]}',
        f'license_monitor_urgent {summary["urgent"]}',
        f'license_monitor_critical {summary["critical"]}',
        f'license_monitor_warning {summary["warning"]}',
        f'license_monitor_active {summary["active"]}',
    ]
    return "\n".join(lines) + "\n"


@app.post("/licenses")
def create_license(
    product_name: str = Form(...), license_type: str = Form("subscription"), category: str = Form("software"),
    target_system: str = Form("-"), owner_name: str = Form("-"), vendor_name: str = Form("-"),
    start_date: str | None = Form(None), end_date: str = Form(...), warning_days: int = Form(60),
    contract_number: str | None = Form(None), document_url: str | None = Form(None), cost: str | None = Form(None),
    currency: str | None = Form("RUB"), auto_renew: bool = Form(False), source: str = Form("manual"),
    comment: str | None = Form(None), db: Session = Depends(get_db),
):
    payload = build_payload_from_form(product_name, license_type, category, target_system, owner_name, vendor_name, start_date, end_date, warning_days, contract_number, document_url, cost, currency, auto_renew, source, comment)
    crud.create_license(db, payload)
    return RedirectResponse(url="/", status_code=303)


@app.post("/licenses/{license_id}/update")
def update_license(
    license_id: int, product_name: str = Form(...), license_type: str = Form("subscription"), category: str = Form("software"),
    target_system: str = Form("-"), owner_name: str = Form("-"), vendor_name: str = Form("-"),
    start_date: str | None = Form(None), end_date: str = Form(...), warning_days: int = Form(60),
    contract_number: str | None = Form(None), document_url: str | None = Form(None), cost: str | None = Form(None),
    currency: str | None = Form("RUB"), auto_renew: bool = Form(False), source: str = Form("manual"),
    comment: str | None = Form(None), db: Session = Depends(get_db),
):
    payload = build_payload_from_form(product_name, license_type, category, target_system, owner_name, vendor_name, start_date, end_date, warning_days, contract_number, document_url, cost, currency, auto_renew, source, comment)
    if crud.update_license(db, license_id, payload) is None:
        raise HTTPException(status_code=404, detail="License not found")
    return RedirectResponse(url=f"/licenses/{license_id}", status_code=303)


@app.post("/licenses/{license_id}/delete")
def delete_license(license_id: int, db: Session = Depends(get_db)):
    crud.delete_license(db, license_id)
    return RedirectResponse(url="/", status_code=303)


@app.get("/export.xlsx")
def export_xlsx(db: Session = Depends(get_db)):
    items = crud.get_all_licenses(db)
    today = date.today()
    wb = Workbook()
    ws = wb.active
    ws.title = "licenses"
    headers = [EXCEL_LABELS[col] for col in EXCEL_COLUMNS] + ["Осталось дней", "Статус"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E5E7EB")
    for item in items:
        ws.append([
            item.product_name, item.license_type, item.category, item.target_system, item.owner_name, item.vendor_name,
            item.start_date, item.end_date, item.warning_days, item.contract_number, item.document_url,
            float(item.cost) if item.cost is not None else None, item.currency, "да" if item.auto_renew else "нет",
            item.source, item.comment, item.days_left(today), item.status,
        ])
    for column_cells in ws.columns:
        length = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[get_column_letter(column_cells[0].column)].width = min(max(length + 2, 12), 45)
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    filename = f"licenses_{today.isoformat()}.xlsx"
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/import.xlsx")
async def import_xlsx(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Upload .xlsx file")
    wb = load_workbook(BytesIO(await file.read()), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return RedirectResponse(url="/", status_code=303)
    header = [str(x).strip() if x is not None else "" for x in rows[0]]
    reverse_labels = {v: k for k, v in EXCEL_LABELS.items()}
    indexes = {reverse_labels.get(name) or name: i for i, name in enumerate(header)}
    for row in rows[1:]:
        if not row or not any(row):
            continue
        try:
            product_name = row[indexes["product_name"]]
            end_date = parse_date(row[indexes["end_date"]])
            if not product_name or not end_date:
                continue
            def val(key, default=None):
                idx = indexes.get(key)
                return row[idx] if idx is not None and idx < len(row) else default
            payload = schemas.LicenseCreate(
                product_name=str(product_name).strip(), license_type=str(val("license_type", "subscription") or "subscription").strip(),
                category=str(val("category", "software") or "software").strip(), target_system=str(val("target_system", "-") or "-").strip(),
                owner_name=str(val("owner_name", "-") or "-").strip(), vendor_name=str(val("vendor_name", "-") or "-").strip(),
                start_date=parse_date(val("start_date")), end_date=end_date, warning_days=int(val("warning_days", 60) or 60),
                contract_number=str(val("contract_number")).strip() if val("contract_number") else None,
                document_url=str(val("document_url")).strip() if val("document_url") else None,
                cost=parse_decimal(val("cost")), currency=str(val("currency", "RUB") or "RUB").strip(),
                auto_renew=parse_bool(val("auto_renew")), source=str(val("source", "excel") or "excel").strip(),
                comment=str(val("comment")).strip() if val("comment") else None,
            )
            crud.create_license(db, payload, actor="excel")
        except Exception:
            continue
    return RedirectResponse(url="/", status_code=303)


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name}
