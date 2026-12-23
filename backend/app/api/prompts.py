from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import PromptTemplate
from app.schemas import PromptTemplateIn

router = APIRouter(prefix="/prompt-templates", tags=["prompt-templates"])


def _serialize(tpl: PromptTemplate) -> dict:
    return {
        "id": tpl.id,
        "name": tpl.name,
        "description": tpl.description,
        "scope": tpl.scope,
        "system_prompt": tpl.system_prompt,
        "user_prompt_template": tpl.user_prompt_template,
        "is_builtin": tpl.is_builtin,
        "updated_at": tpl.updated_at,
    }


@router.get("")
async def list_templates(db: AsyncSession = Depends(get_db)) -> list[dict]:
    res = await db.execute(
        select(PromptTemplate).order_by(PromptTemplate.is_builtin.desc(), PromptTemplate.name.asc())
    )
    return [_serialize(t) for t in res.scalars().all()]


@router.post("", status_code=201)
async def create_template(req: PromptTemplateIn, db: AsyncSession = Depends(get_db)) -> dict:
    tpl = PromptTemplate(
        name=req.name.strip(),
        description=req.description.strip(),
        scope=req.scope,
        system_prompt=req.system_prompt,
        user_prompt_template=req.user_prompt_template,
        is_builtin=False,
    )
    db.add(tpl)
    await db.commit()
    await db.refresh(tpl)
    return _serialize(tpl)


@router.put("/{template_id}")
async def update_template(template_id: str, req: PromptTemplateIn, db: AsyncSession = Depends(get_db)) -> dict:
    tpl = await db.get(PromptTemplate, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Prompt 模板不存在")
    tpl.name = req.name.strip()
    tpl.description = req.description.strip()
    tpl.scope = req.scope
    tpl.system_prompt = req.system_prompt
    tpl.user_prompt_template = req.user_prompt_template
    await db.commit()
    await db.refresh(tpl)
    return _serialize(tpl)


@router.delete("/{template_id}")
async def delete_template(template_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    tpl = await db.get(PromptTemplate, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Prompt 模板不存在")
    if tpl.is_builtin:
        raise HTTPException(status_code=400, detail="内置模板不可删除，可直接编辑或复制新建")
    await db.delete(tpl)
    await db.commit()
    return {"ok": True}
