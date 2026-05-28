import re
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from bisheng.api.v1.schemas import resp_200
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.database.models.assistant import AssistantDao
from bisheng.database.models.flow import FlowDao, FlowType
from bisheng.database.models.role_access import AccessType
from bisheng.database.models.share_theme_config import ShareThemeConfigDao


router = APIRouter(prefix='/share-theme', tags=['ShareTheme'])

RESOURCE_TYPES = {'skill', 'flow', 'assistant'}
THEME_KEYS = {
    'backgroundColor',
    'fontColor',
    'fontSize',
    'userBubbleColor',
    'botBubbleColor',
    'userIcon',
    'botIcon',
}
HEX_COLOR_RE = re.compile(r'^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')
ICON_PATH_RE = re.compile(r'^icon/[^\\/:*?"<>|]+\.(?:png|jpg|jpeg|webp)$', re.IGNORECASE)
HTTP_URL_RE = re.compile(r'^https?://', re.IGNORECASE)
DATA_IMAGE_RE = re.compile(r'^data:image/(?:png|jpeg|jpg|webp);base64,', re.IGNORECASE)


class ShareThemeSaveReq(BaseModel):
    theme: Dict[str, Optional[str]] = Field(default_factory=dict)


def _validate_resource_type(resource_type: str) -> None:
    if resource_type not in RESOURCE_TYPES:
        raise HTTPException(status_code=400, detail='invalid resource type')


def _validate_color(value: str, field_name: str) -> None:
    if value and not HEX_COLOR_RE.match(value):
        raise HTTPException(status_code=400, detail=f'invalid {field_name}')


def _validate_icon(value: str, field_name: str) -> None:
    if not value:
        return
    if HTTP_URL_RE.match(value) or DATA_IMAGE_RE.match(value):
        return
    if '..' in value.split('/') or not ICON_PATH_RE.match(value):
        raise HTTPException(status_code=400, detail=f'invalid {field_name}')


def _sanitize_theme(theme: Dict[str, Optional[str]]) -> Dict[str, str]:
    clean_theme: Dict[str, str] = {}
    for key, value in theme.items():
        if key not in THEME_KEYS or value is None:
            continue
        clean_theme[key] = str(value).strip()

    for key in ['backgroundColor', 'fontColor', 'userBubbleColor', 'botBubbleColor']:
        if key in clean_theme:
            _validate_color(clean_theme[key], key)

    if 'fontSize' in clean_theme and clean_theme['fontSize']:
        try:
            font_size = float(clean_theme['fontSize'])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail='invalid fontSize') from exc
        if font_size < 10 or font_size > 32:
            raise HTTPException(status_code=400, detail='invalid fontSize')

    for key in ['userIcon', 'botIcon']:
        if key in clean_theme:
            _validate_icon(clean_theme[key], key)

    return clean_theme


async def _resolve_resource_id(resource_type: str, resource_id: str) -> str:
    if resource_type == 'assistant':
        assistant = await AssistantDao.aget_assistant_by_id_or_assistant_code(resource_id)
        if not assistant or assistant.is_delete:
            raise HTTPException(status_code=404, detail='resource not found')
        return assistant.id

    if resource_type == 'flow':
        flow = await FlowDao.aget_flow_by_id_or_workflow_code(resource_id)
    else:
        flow = await FlowDao.aget_flow_by_id(resource_id)
    if not flow:
        raise HTTPException(status_code=404, detail='resource not found')

    expected_flow_type = FlowType.WORKFLOW.value if resource_type == 'flow' else FlowType.FLOW.value
    if flow.flow_type != expected_flow_type:
        raise HTTPException(status_code=404, detail='resource not found')
    return flow.id


async def _check_write_permission(resource_type: str, resource_id: str, login_user: UserPayload) -> None:
    if resource_type == 'assistant':
        assistant = await AssistantDao.aget_assistant_by_id_or_assistant_code(resource_id)
        if not assistant or assistant.is_delete:
            raise HTTPException(status_code=404, detail='resource not found')
        if not await login_user.async_access_check(assistant.user_id, assistant.id, AccessType.ASSISTANT_WRITE):
            raise HTTPException(status_code=403, detail='permission denied')
        return

    if resource_type == 'flow':
        flow = await FlowDao.aget_flow_by_id_or_workflow_code(resource_id)
    else:
        flow = await FlowDao.aget_flow_by_id(resource_id)
    if not flow:
        raise HTTPException(status_code=404, detail='resource not found')

    expected_flow_type = FlowType.WORKFLOW.value if resource_type == 'flow' else FlowType.FLOW.value
    access_type = AccessType.WORKFLOW_WRITE if resource_type == 'flow' else AccessType.FLOW_WRITE

    if flow.flow_type != expected_flow_type:
        raise HTTPException(status_code=404, detail='resource not found')
    if not await login_user.async_access_check(flow.user_id, flow.id, access_type):
        raise HTTPException(status_code=403, detail='permission denied')


@router.get('/{resource_type}/{resource_id}')
async def get_share_theme(resource_type: str, resource_id: str):
    _validate_resource_type(resource_type)
    resource_id = await _resolve_resource_id(resource_type, resource_id)
    config = await ShareThemeConfigDao.get_by_resource(resource_type, resource_id)
    return resp_200(data={'theme': config.theme_config if config else {}})


@router.put('/{resource_type}/{resource_id}')
async def save_share_theme(*,
                           resource_type: str,
                           resource_id: str,
                           req: ShareThemeSaveReq,
                           login_user: UserPayload = Depends(UserPayload.get_login_user)):
    _validate_resource_type(resource_type)
    await _check_write_permission(resource_type, resource_id, login_user)
    resource_id = await _resolve_resource_id(resource_type, resource_id)
    clean_theme = _sanitize_theme(req.theme)
    config = await ShareThemeConfigDao.upsert(resource_type, resource_id, clean_theme, login_user.user_id)
    return resp_200(data={'theme': config.theme_config})
