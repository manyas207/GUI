"""Publish project bundles for GitHub Pages."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from backend.config import PROJECTS_DIR, PUBLISH_DIR, WEB_DIR
from backend.projects.publish import publish_project

router = APIRouter(tags=["publish"])


@router.post("/api/projects/{project_id}/publish")
async def publish_lst_project(project_id: str) -> JSONResponse:
    try:
        result = publish_project(
            project_id,
            projects_dir=PROJECTS_DIR,
            publish_dir=PUBLISH_DIR,
            web_dir=WEB_DIR,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return JSONResponse(content=result)
