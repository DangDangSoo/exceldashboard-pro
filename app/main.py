"""
FastAPI 라우터. 이음새 원칙 #1: 여기는 core 모듈 호출만 하고,
파싱/타입판별/통계 로직 자체는 절대 여기 두지 않는다.
"""
import uuid

from fastapi import FastAPI, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.aggregate import group_aggregate, pivot_table
from app.core.charts import recommend_charts, render_aggregate_chart, render_chart, render_pivot_chart
from app.core.errors import AppError
from app.core.infer_types import infer_types, missing_rate_for
from app.core.parse import dataframe_preview, parse_file
from app.core.stats import compute_stats, overall_missing_rate
from app.models import (
    AggregateResult,
    AggregateSpec,
    ChartRecommendation,
    ChartSpec,
    Dataset,
    PivotResult,
    PivotSpec,
    StatsResponse,
    TypeCorrectionRequest,
)
from app.session_store import SessionEntry, session_store

PREVIEW_ROWS = 20

app = FastAPI(title="Excel2Dashboard (Basic) — v1.0")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    # 견고성: 예상 못한 서버 예외도 프로세스를 죽이지 않고 사용자에게 보이는 메시지로 응답한다.
    return JSONResponse(
        status_code=500,
        content={"detail": f"예상치 못한 서버 오류가 발생했습니다: {exc}"},
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/upload", response_model=Dataset)
async def upload(file: UploadFile):
    content = await file.read()
    df = parse_file(file.filename or "", content)
    columns = infer_types(df)

    dataset_id = str(uuid.uuid4())
    session_store.put(dataset_id, SessionEntry(df=df, filename=file.filename or "", columns=columns))

    return Dataset(
        id=dataset_id,
        filename=file.filename or "",
        row_count=df.shape[0],
        col_count=df.shape[1],
        columns=columns,
        preview=dataframe_preview(df, PREVIEW_ROWS),
    )


@app.put("/api/datasets/{dataset_id}/column-type", response_model=Dataset)
async def correct_column_type(dataset_id: str, body: TypeCorrectionRequest):
    entry = session_store.get(dataset_id)
    if entry is None:
        raise AppError("세션에서 데이터셋을 찾을 수 없습니다. 새로고침 후 다시 업로드해주세요.", status_code=404)

    updated_columns = session_store.set_column_type(dataset_id, body.column, body.dtype)
    if updated_columns is None:
        raise AppError(f"열을 찾을 수 없습니다: {body.column}", status_code=404)

    # 수동 교정 시 결측률도 새 타입 기준으로 다시 계산한다 (PRD 3.3: 교정 시 통계 재계산).
    for col_meta in updated_columns:
        if col_meta.name == body.column:
            col_meta.missing_rate = missing_rate_for(entry.df[body.column], body.dtype)

    return Dataset(
        id=dataset_id,
        filename=entry.filename,
        row_count=entry.df.shape[0],
        col_count=entry.df.shape[1],
        columns=updated_columns,
        preview=dataframe_preview(entry.df, PREVIEW_ROWS),
    )


@app.get("/api/datasets/{dataset_id}/stats", response_model=StatsResponse)
async def get_stats(dataset_id: str):
    entry = session_store.get(dataset_id)
    if entry is None:
        raise AppError("세션에서 데이터셋을 찾을 수 없습니다. 새로고침 후 다시 업로드해주세요.", status_code=404)

    columns_stats = compute_stats(entry.df, entry.columns)
    return StatsResponse(
        dataset_id=dataset_id,
        row_count=entry.df.shape[0],
        col_count=entry.df.shape[1],
        total_missing_rate=overall_missing_rate(entry.df),
        columns=columns_stats,
    )


def _get_entry_or_404(dataset_id: str) -> SessionEntry:
    entry = session_store.get(dataset_id)
    if entry is None:
        raise AppError("세션에서 데이터셋을 찾을 수 없습니다. 새로고침 후 다시 업로드해주세요.", status_code=404)
    return entry


@app.get("/api/datasets/{dataset_id}/chart-recommendations", response_model=list[ChartRecommendation])
async def chart_recommendations(dataset_id: str):
    entry = _get_entry_or_404(dataset_id)
    return recommend_charts(entry.columns)


@app.post("/api/datasets/{dataset_id}/chart")
async def create_chart(dataset_id: str, spec: ChartSpec):
    entry = _get_entry_or_404(dataset_id)
    png_bytes = render_chart(entry.df, entry.columns, spec)
    return Response(content=png_bytes, media_type="image/png")


@app.post("/api/datasets/{dataset_id}/aggregate", response_model=AggregateResult)
async def aggregate(dataset_id: str, spec: AggregateSpec):
    entry = _get_entry_or_404(dataset_id)
    result = group_aggregate(entry.df, entry.columns, spec)
    return AggregateResult(**result)


@app.post("/api/datasets/{dataset_id}/aggregate/chart")
async def aggregate_chart(dataset_id: str, spec: AggregateSpec):
    entry = _get_entry_or_404(dataset_id)
    result = group_aggregate(entry.df, entry.columns, spec)
    png_bytes = render_aggregate_chart(result)
    return Response(content=png_bytes, media_type="image/png")


@app.post("/api/datasets/{dataset_id}/pivot", response_model=PivotResult)
async def pivot(dataset_id: str, spec: PivotSpec):
    entry = _get_entry_or_404(dataset_id)
    result = pivot_table(entry.df, entry.columns, spec)
    return PivotResult(**result)


@app.post("/api/datasets/{dataset_id}/pivot/chart")
async def pivot_chart(dataset_id: str, spec: PivotSpec):
    entry = _get_entry_or_404(dataset_id)
    result = pivot_table(entry.df, entry.columns, spec)
    png_bytes = render_pivot_chart(result)
    return Response(content=png_bytes, media_type="image/png")
