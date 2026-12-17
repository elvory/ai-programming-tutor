"""Local-only execution capability and bounded request transport."""
import secrets

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.http_boundary import LocalAPIBoundary as ExecutionBoundaryMiddleware
from .schemas import ExecutionRequest, ExecutionResponse
from .service import ExecutionRejected


def install_execution(app, service, evidence):
    token = secrets.token_urlsafe(32)
    app.add_middleware(ExecutionBoundaryMiddleware, service=service, token=token)
    router = APIRouter(prefix="/api/execution")

    @router.get("/session")
    def session():
        return JSONResponse({"token": token, "capabilities": service.capabilities()},
                            headers={"Cache-Control": "no-store", "Vary": "Origin"})

    @router.post("/run", response_model=ExecutionResponse)
    def run(payload: ExecutionRequest):
        try:
            result = service.run(payload)
            result.execution_id = evidence.issue(payload, result)
            return result
        except ExecutionRejected as error:
            headers = {"Retry-After": "1"} if error.status_code == 429 else {}
            return JSONResponse(status_code=error.status_code,
                                content={"detail": error.message, "error_code": error.error_code}, headers=headers)

    app.include_router(router)
