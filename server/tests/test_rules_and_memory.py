import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm import OpenAICompatibleClient


def test_memory_crud_and_parcel_auto_rule(client: TestClient, auth_headers: dict[str, str]) -> None:
    # Seeded memories exist
    mems = client.get("/api/v1/memory", headers=auth_headers).json()["memories"]
    keys = {m["key"] for m in mems}
    assert {"home_city", "preferred_transit", "station_buffer_minutes"} <= keys

    # Upsert custom preference
    put_resp = client.put(
        "/api/v1/memory/preferred_transit",
        headers=auth_headers,
        json={"value": "打车", "category": "travel"},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["value"] == "打车"

    # Parcel notification uses AUTO rule (no approval notification needed)
    parcel_resp = client.post(
        "/api/v1/events",
        headers=auth_headers,
        json={
            "type": "notification",
            "source": "com.cainiao.wireless",
            "title": "菜鸟驿站取件通知",
            "text": "您的包裹已到达小区驿站，凭取件码 12-3-4058 领取。",
        },
    )
    assert parcel_resp.status_code == 200
    p_data = parcel_resp.json()
    assert p_data["autonomy_level"] == "AUTO"
    assert p_data["status"] == "scheduled"

    # Delete memory
    del_resp = client.delete("/api/v1/memory/last_parcel", headers=auth_headers)
    assert del_resp.status_code == 200


def test_xiaoai_delegation_rule_toggle(client: TestClient, auth_headers: dict[str, str]) -> None:
    # By default xiaoai_delegation asks approval
    first = client.post(
        "/api/v1/events",
        headers=auth_headers,
        json={"type": "chat", "source": "dot", "text": "让超级小爱帮我打开客厅空调"},
    )
    assert first.status_code == 200
    assert first.json()["status"] == "waiting_approval"

    # Switch xiaoai_delegation to AUTO
    upd = client.put(
        "/api/v1/rules/xiaoai_delegation",
        headers=auth_headers,
        json={"autonomy_level": "AUTO"},
    )
    assert upd.status_code == 200
    assert upd.json()["autonomy_level"] == "AUTO"

    second = client.post(
        "/api/v1/events",
        headers=auth_headers,
        json={"type": "chat", "source": "dot", "text": "让超级小爱给张三发微信说我晚点到"},
    )
    assert second.status_code == 200
    assert second.json()["autonomy_level"] == "AUTO"

    actions = client.get("/api/v1/device/actions?status=pending", headers=auth_headers).json()["actions"]
    xiaoai_actions = [a for a in actions if a["action_type"] == "CALL_SUPER_XIAOAI"]
    assert len(xiaoai_actions) == 1
    assert "张三" in xiaoai_actions[0]["payload"]["command"]


@pytest.mark.asyncio
async def test_openai_compatible_client_parses_fenced_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer sk-test"
        body = json.loads(request.content)
        assert body["model"] == "deepseek-chat"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"title": "测试", "options": []}\n```'
                        }
                    }
                ]
            },
        )

    llm = OpenAICompatibleClient(
        base_url="https://api.deepseek.com/v1",
        api_key="sk-test",
        model="deepseek-chat",
        transport=httpx.MockTransport(handler),
    )
    res = await llm.chat_json("sys", "usr")
    assert res == {"title": "测试", "options": []}
