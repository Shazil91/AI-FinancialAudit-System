import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.api.routes.auth import router as auth_router
from app.api.routes.document_qa import router as document_qa_router
from app.api.routes.document import router as documents_router
from app.core.limiter import limiter
from app.api.routes.financial_statement import (
    router as financial_statements_router,
)
from app.api.routes.transaction_journal import (
    router as transaction_journal_router,
)
from app.api.routes.audit_analysis import (
    router as audit_analysis_router,
)
from app.api.routes.transaction_reconciliation import (
    router as transaction_reconciliation_router,
)
from app.api.routes.audit_report import (
    router as audit_report_router,
)
from app.api.routes.transaction_review import (
    router as transaction_review_router,
)
from app.api.routes.general_ledger import (
    router as general_ledger_router,
)
from app.api.routes.organization import router as organization_router
from app.api.routes.chart_of_accounts import router as chart_of_accounts_router
from app.api.routes.audit_trail import router as audit_trail_router
# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(
    title="AI Financial Audit API",
    description="API for financial document processing and question answering.",
    version="1.0.0",
)


# --------------------------------------------------
# Rate limiting
# --------------------------------------------------

app.state.limiter = limiter

app.add_exception_handler(
    RateLimitExceeded,
    _rate_limit_exceeded_handler,
)


# --------------------------------------------------
# HTTP exception handler
# --------------------------------------------------

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
):
    # Never expose internal server error details.
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )


# --------------------------------------------------
# Request validation handler
# --------------------------------------------------

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    # Do not return submitted input values to the client.
    errors = [
        {
            "loc": list(error["loc"]),
            "msg": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]

    return JSONResponse(
        status_code=422,
        content={"detail": errors},
    )


# --------------------------------------------------
# Unexpected exception handler
# --------------------------------------------------

@app.exception_handler(Exception)
async def unexpected_exception_handler(
    request: Request,
    exc: Exception,
):
    logger.exception(
        "Unhandled exception during %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred."
        },
    )


# --------------------------------------------------
# Routes
# --------------------------------------------------

app.include_router(document_qa_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(financial_statements_router, prefix="/api/v1")
app.include_router(audit_analysis_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(audit_report_router, prefix="/api/v1")
app.include_router(
    transaction_reconciliation_router,
    prefix="/api/v1",
)

app.include_router(
    transaction_review_router,
    prefix="/api/v1",
)
app.include_router(
    transaction_journal_router,
    prefix="/api/v1",
)
app.include_router(general_ledger_router, prefix="/api/v1")
app.include_router(organization_router, prefix="/api/v1")
app.include_router(chart_of_accounts_router, prefix="/api/v1")
app.include_router(audit_trail_router, prefix="/api/v1")
@app.get("/")
def root():
    return {"message": "AI Financial Audit API is running."}


@app.get("/health")
def health_check():
    return {"status": "healthy"}