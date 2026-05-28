# -*- coding: utf-8 -*-
import json
import sys
import time

import requests

# 不打印完整 traceback，只展示异常消息。
sys.tracebacklimit = 0

WORKFLOW_CODE = "fab639dc25114ae7a7daa194eea5ce47"
URL = "http://localhost:3001/api/v2/workflow/invoke"
REQUEST_TIMEOUT = 180

HEADERS = {
    "Content-Type": "application/json",
    "X-API-Key": "bk_GP_9G6r230CQ6Gmg0kbbYWF48eL-DnvbLUeqCKsNF80",
}

ARTICLE_TEXT = """“现代化大公司创造出来的奴隶制形式令人非常惊奇。
最好的奴隶就是你支付给他超额工资，让他意识到自己不值这个钱，同时又很害怕失去眼前的一切。”

Skin in the game 的含义是：赌局之中，自己下注。真正要承担风险，产出才有价值。
请基于这段内容生成一个标题。"""


def invoke(session: requests.Session, payload: dict) -> dict:
    try:
        response = session.post(URL, headers=HEADERS, json=payload, timeout=REQUEST_TIMEOUT)
    except requests.exceptions.RequestException as exc:
        return {"status_code": None, "status_message": f"request error: {exc}"}

    try:
        body = response.json()
    except ValueError:
        return {
            "status_code": response.status_code,
            "status_message": "non-JSON response",
            "raw_text": response.text,
        }

    if response.status_code >= 400:
        return {
            "status_code": response.status_code,
            "status_message": "HTTP error",
            "data": body,
        }

    return body


def require_ok_response(result: dict, step_label: str) -> dict | None:
    if not isinstance(result, dict):
        print(f"{step_label} 返回不是 JSON 对象，实际类型: {type(result)}")
        return None

    status_code = result.get("status_code")
    if status_code not in (None, 200):
        print(f"{step_label} 调用失败，status_code={status_code}, status_message={result.get('status_message')}")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return None

    data = result.get("data")
    if not isinstance(data, dict):
        print(f"{step_label} 返回没有有效 data，status_code={status_code}, status_message={result.get('status_message')}")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return None

    return data


def find_error_event(events: list[dict]) -> dict | None:
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("event") == "error":
            return event
        data = event.get("data")
        if isinstance(data, dict) and data.get("status_code") not in (None, 200):
            return event
        output_schema = event.get("output_schema")
        if isinstance(output_schema, dict):
            message = output_schema.get("message")
            if isinstance(message, dict) and message.get("status_code") not in (None, 200):
                return event
    return None


def find_input_event(events: list[dict]) -> dict | None:
    for event in events:
        if isinstance(event, dict) and event.get("event") == "input":
            return event
    return None


def extract_input_event(data: dict, step_label: str) -> tuple[str, str, str] | None:
    session_id = data.get("session_id")
    events = data.get("events")

    if not session_id:
        print(f"{step_label} 返回 data 里没有 session_id，无法继续")
        return None
    if not isinstance(events, list):
        print(f"{step_label} 返回 data 里没有 events 列表，无法继续")
        return None

    error_event = find_error_event(events)
    if error_event:
        print(f"{step_label} 已返回错误事件，不再继续提交 input：")
        print(json.dumps(error_event, ensure_ascii=False, indent=2))
        return None

    input_event = find_input_event(events)
    if input_event is None:
        print(f"{step_label} 返回里没有 input 事件，说明工作流没有停在等待输入状态")
        print(json.dumps(events, ensure_ascii=False, indent=2))
        return None

    message_id = input_event.get("message_id")
    node_id = input_event.get("node_id")
    if not message_id or not node_id:
        print("input 事件里缺少 message_id 或 node_id，无法继续")
        print(json.dumps(input_event, ensure_ascii=False, indent=2))
        return None

    return session_id, message_id, node_id


def main() -> int:
    with requests.Session() as session:
        # 第一步：启动工作流，不传 session_id。必须等它返回 input 事件后才进入第二步。
        payload1 = {
            "workflow_code": WORKFLOW_CODE,
            "stream": False,
        }

        result1 = invoke(session, payload1)
        print("第一次返回：")
        print(json.dumps(result1, ensure_ascii=False, indent=2))

        data1 = require_ok_response(result1, "第一次")
        if data1 is None:
            return 1

        input_info = extract_input_event(data1, "第一次")
        if input_info is None:
            return 1

        session_id, message_id, node_id = input_info
        print("本次 session_id:", session_id)
        print("本次 message_id:", message_id)
        print("本次 node_id:", node_id)

        # 给后端一点时间完成 INPUT 状态和运行态写入。正常不需要很久，但这能避免极端调度抖动。
        time.sleep(0.3)

        # 第二步：提交输入。session_id/message_id/node_id 必须来自第一次返回。
        payload2 = {
            "workflow_code": WORKFLOW_CODE,
            "stream": False,
            "session_id": session_id,
            "message_id": message_id,
            "input": {
                node_id: {
                    "category": "起一个标题",
                    "text_input": ARTICLE_TEXT,
                }
            },
        }

        print("第二次请求 payload：")
        print(json.dumps(payload2, ensure_ascii=False, indent=2))

        result2 = invoke(session, payload2)
        print("第二次返回：")
        print(json.dumps(result2, ensure_ascii=False, indent=2))

        data2 = require_ok_response(result2, "第二次")
        if data2 is None:
            return 1

        events2 = data2.get("events")
        if isinstance(events2, list):
            error_event = find_error_event(events2)
            if error_event:
                print("第二次返回包含工作流错误事件：")
                print(json.dumps(error_event, ensure_ascii=False, indent=2))
                return 1

        return 0


if __name__ == "__main__":
    sys.exit(main())
