import asyncio
import json
import os
import shutil
import tempfile
import time
import traceback
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

import local_model
from text_sanitization import document_loading
from text_sanitization.changes_log import build_changes_log
from web_app.auth import get_optional_user
from web_app.database import get_db
from web_app.routes_history import save_history_entry
from web_app.services.rate_limiter import anonymous_rewrite_limiter, check_rate_limit, update_usage
from web_app.services.local_pipeline import local_rewrite_generator
from web_app.services.rewrite_pipeline import rewrite_stream_generator

router = APIRouter()

@router.post("/api/process")
async def process_text(
    request: Request,
    action: str = Form(...),
    text: str = Form(..., min_length=1),
    strength: str = Form("medium"),
    facts: Literal["free", "exact"] = Form("free"),
    engine: Literal["cloud", "local"] = Form("cloud"),
    db: Session = Depends(get_db),
):
    try:

        # offload to a thread — build_changes_log is CPU-bound and would block the event loop
        clean_text_val, changes = await asyncio.to_thread(build_changes_log, text)
        
        changes_list = [
            {
                "description": c.description,
                "text_before": c.text_before, 
                "text_after": c.text_after
            } 
            for c in changes
        ]

        # resolve the user from the Authorization header (None if anonymous)
        user = get_optional_user(request, db)

        if action == "clean":
            if user:
                save_history_entry(db, user.id, "clean", text, clean_text_val)

            return JSONResponse({
                "clean_text": clean_text_val,
                "changes": changes_list
            })

        elif action == "rewrite":
            t0 = time.time()

            if engine == "local":
                if not local_model.base_url():
                    raise HTTPException(status_code=400, detail="No language model is set up on this computer.")
                # it costs nothing but the user's own time, so there is no limit
                return StreamingResponse(
                    local_rewrite_generator(text, clean_text_val, db, user, changes_list),
                    media_type="application/x-ndjson"
                )

            # logged-in users get a char-based rate limit, anonymous users get IP-based
            if user:
                is_allowed, error_msg = check_rate_limit(user, db, len(clean_text_val))
                if not is_allowed:
                    async def error_generator():
                         yield json.dumps({"type": "error", "data": error_msg}) + "\n"
                    return StreamingResponse(error_generator(), media_type="application/x-ndjson")

                # charge usage upfront before we start the rewrite
                update_usage(user, db, len(clean_text_val))
            else:
                is_allowed, error_msg = anonymous_rewrite_limiter.check(request)
                if not is_allowed:
                    async def error_generator():
                         yield json.dumps({"type": "error", "data": error_msg}) + "\n"
                    return StreamingResponse(error_generator(), media_type="application/x-ndjson")

            # SSE-style streaming — chunks arrive as newline-delimited JSON
            return StreamingResponse(
                rewrite_stream_generator(text, clean_text_val, request, db, user, changes_list, t0, strength, facts),
                media_type="application/x-ndjson"
            )
            
        else:
            raise HTTPException(status_code=400, detail="Invalid action")

    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/api/engines")
async def engines():
    """What the page can offer: rewriting on this computer needs a model, see text-rewriting/local_model.py."""
    return {"local": bool(local_model.base_url()), "cloud": bool(os.getenv("CF_ACCOUNT_ID"))}

@router.post("/api/upload")
async def upload_file(file: UploadFile = File(...)):
    tmp_path = None
    try:
        # create the temp file, then close it so save_upload_file can reopen it
        with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{file.filename}") as tmp:
            tmp_path = tmp.name

        def save_upload_file():
            with open(tmp_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)

        await asyncio.to_thread(save_upload_file)
            
        try:
            content = await asyncio.to_thread(document_loading.load_file_content, tmp_path)
        # always clean up the temp file, even if content extraction fails
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
        
        return {"content": content}
    except Exception as e:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise HTTPException(status_code=500, detail=f"File processing failed: {str(e)}")