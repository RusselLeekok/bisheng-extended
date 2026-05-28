# -*- coding: utf-8 -*-
"""
MinerU API 手动测试脚本。

默认 API 地址使用用户提供的 https://kumi.xmlii.cn。如需切换官方服务：
    --base-url https://mineru.net

示例：
    python test_mineru_api.py agent-url --url https://cdn-mineru.openxlab.org.cn/demo/example.pdf
    python test_mineru_api.py agent-file --file .\demo.pdf --page-range 1-10
    $env:MINERU_TOKEN="your-token"
    python test_mineru_api.py precision-url --url https://cdn-mineru.openxlab.org.cn/demo/example.pdf
    python test_mineru_api.py query-agent --task-id <task_id>
    python test_mineru_api.py query-precision --task-id <task_id>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests


DEFAULT_BASE_URL = "https://kumi.xmlii.cn"
DEFAULT_TIMEOUT = 300
DEFAULT_INTERVAL = 3
REQUEST_TIMEOUT = 60

RUNNING_STATES = {"waiting-file", "uploading", "pending", "running", "converting"}
DONE_STATE = "done"
FAILED_STATE = "failed"


class MinerUApiError(RuntimeError):
    pass


def pretty_print(data: Any, title: str | None = None) -> None:
    if title:
        print(f"\n=== {title} ===")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def normalize_base_url(base_url: str) -> str:
    return base_url.rstrip("/")


def request_json(
    session: requests.Session,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        response = session.request(
            method,
            url,
            headers=headers,
            json=json_body,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise MinerUApiError(f"请求失败: {exc}") from exc

    try:
        body = response.json()
    except ValueError as exc:
        raise MinerUApiError(
            f"响应不是 JSON: HTTP {response.status_code}, body={response.text[:500]}"
        ) from exc

    if response.status_code >= 400:
        pretty_print(body, f"HTTP {response.status_code} 错误响应")
        raise MinerUApiError(f"HTTP 状态码异常: {response.status_code}")

    if body.get("code") != 0:
        pretty_print(body, "业务错误响应")
        raise MinerUApiError(f"MinerU code != 0: {body.get('code')}, msg={body.get('msg')}")

    return body


def build_parse_payload(args: argparse.Namespace, *, include_url: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "language": args.language,
        "enable_table": args.enable_table,
        "is_ocr": args.is_ocr,
        "enable_formula": args.enable_formula,
    }
    if include_url:
        payload["url"] = args.url
        if args.file_name:
            payload["file_name"] = args.file_name
    else:
        payload["file_name"] = Path(args.file).name
    if args.page_range:
        payload["page_range"] = args.page_range
    return payload


def agent_submit_url(session: requests.Session, args: argparse.Namespace) -> str:
    url = f"{normalize_base_url(args.base_url)}/api/v1/agent/parse/url"
    payload = build_parse_payload(args, include_url=True)
    result = request_json(session, "POST", url, json_body=payload)
    pretty_print(result, "提交 URL 解析任务响应")
    return result["data"]["task_id"]


def agent_submit_file(session: requests.Session, args: argparse.Namespace) -> str:
    file_path = Path(args.file)
    if not file_path.is_file():
        raise MinerUApiError(f"文件不存在: {file_path}")

    url = f"{normalize_base_url(args.base_url)}/api/v1/agent/parse/file"
    payload = build_parse_payload(args, include_url=False)
    result = request_json(session, "POST", url, json_body=payload)
    pretty_print(result, "获取签名上传 URL 响应")

    task_id = result["data"]["task_id"]
    file_url = result["data"]["file_url"]
    with file_path.open("rb") as file_obj:
        upload_response = session.put(file_url, data=file_obj, timeout=REQUEST_TIMEOUT)
    if upload_response.status_code not in (200, 201):
        raise MinerUApiError(
            f"上传文件失败: HTTP {upload_response.status_code}, body={upload_response.text[:500]}"
        )

    print(f"文件上传成功，task_id={task_id}")
    return task_id


def precision_submit_url(session: requests.Session, args: argparse.Namespace) -> str:
    token = args.token or os.getenv("MINERU_TOKEN")
    if not token:
        raise MinerUApiError("精准解析需要 token，请通过 --token 或 MINERU_TOKEN 环境变量提供")

    url = f"{normalize_base_url(args.base_url)}/api/v4/extract/task"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }
    payload: dict[str, Any] = {
        "url": args.url,
        "model_version": args.model_version,
        "language": args.language,
        "enable_table": args.enable_table,
        "is_ocr": args.is_ocr,
        "enable_formula": args.enable_formula,
        "no_cache": args.no_cache,
    }
    if args.data_id:
        payload["data_id"] = args.data_id
    if args.page_ranges:
        payload["page_ranges"] = args.page_ranges
    if args.extra_format:
        payload["extra_formats"] = args.extra_format

    result = request_json(session, "POST", url, headers=headers, json_body=payload)
    pretty_print(result, "提交精准解析任务响应")
    return result["data"]["task_id"]


def query_agent(session: requests.Session, args: argparse.Namespace) -> dict[str, Any]:
    url = f"{normalize_base_url(args.base_url)}/api/v1/agent/parse/{args.task_id}"
    return request_json(session, "GET", url)


def query_precision(session: requests.Session, args: argparse.Namespace) -> dict[str, Any]:
    token = args.token or os.getenv("MINERU_TOKEN")
    if not token:
        raise MinerUApiError("精准解析查询需要 token，请通过 --token 或 MINERU_TOKEN 环境变量提供")

    url = f"{normalize_base_url(args.base_url)}/api/v4/extract/task/{args.task_id}"
    headers = {"Authorization": f"Bearer {token}"}
    return request_json(session, "GET", url, headers=headers)


def poll_until_done(
    session: requests.Session,
    args: argparse.Namespace,
    query_func,
) -> dict[str, Any]:
    deadline = time.time() + args.timeout
    last_state = None
    while time.time() < deadline:
        result = query_func(session, args)
        data = result.get("data") or {}
        state = data.get("state")
        if state != last_state:
            pretty_print(result, "当前任务状态")
            last_state = state

        if state == DONE_STATE:
            return result
        if state == FAILED_STATE:
            raise MinerUApiError(f"任务失败: {data.get('err_msg') or result.get('msg')}")
        if state not in RUNNING_STATES:
            pretty_print(result, "未知任务状态")
            raise MinerUApiError(f"未知任务状态: {state}")

        time.sleep(args.interval)

    raise MinerUApiError(f"轮询超时，请稍后手动查询 task_id={args.task_id}")


def download_markdown(session: requests.Session, markdown_url: str, output: str | None) -> None:
    response = session.get(markdown_url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    if output:
        output_path = Path(output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(response.text, encoding="utf-8")
        print(f"Markdown 已保存: {output_path}")
    else:
        print("\n=== Markdown 内容预览 ===")
        print(response.text[:4000])


def print_result_hint(session: requests.Session, args: argparse.Namespace, result: dict[str, Any]) -> None:
    data = result.get("data") or {}
    markdown_url = data.get("markdown_url")
    full_zip_url = data.get("full_zip_url")
    if markdown_url:
        print(f"Markdown 下载链接: {markdown_url}")
        if args.download_markdown:
            download_markdown(session, markdown_url, args.output)
    if full_zip_url:
        print(f"完整结果 zip 下载链接: {full_zip_url}")


def add_common_agent_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--language", default="ch", help="解析语言，默认 ch")
    parser.add_argument("--page-range", default=None, help="轻量接口页码范围，如 1-10 或 5")
    parser.add_argument("--enable-table", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--is-ocr", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--enable-formula", action=argparse.BooleanOptionalAction, default=True)


def add_poll_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-poll", action="store_true", help="只提交任务，不轮询结果")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="轮询超时时间，单位秒")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="轮询间隔，单位秒")
    parser.add_argument("--download-markdown", action="store_true", help="轻量接口完成后下载 Markdown")
    parser.add_argument("--output", default=None, help="Markdown 保存路径；不提供则打印预览")


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MinerU API 手动测试脚本")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API 根地址")

    subparsers = parser.add_subparsers(dest="command", required=True)

    agent_url = subparsers.add_parser("agent-url", help="轻量接口：通过远程 URL 解析")
    agent_url.add_argument("--url", required=True, help="远程文件 URL")
    agent_url.add_argument("--file-name", default=None, help="可选文件名，用于辅助判断文件类型")
    add_common_agent_args(agent_url)
    add_poll_args(agent_url)

    agent_file = subparsers.add_parser("agent-file", help="轻量接口：本地文件签名上传解析")
    agent_file.add_argument("--file", required=True, help="本地文件路径")
    add_common_agent_args(agent_file)
    add_poll_args(agent_file)

    precision_url = subparsers.add_parser("precision-url", help="精准接口：通过远程 URL 解析")
    precision_url.add_argument("--url", required=True, help="远程文件 URL")
    precision_url.add_argument("--token", default=None, help="MinerU token；也可用 MINERU_TOKEN")
    precision_url.add_argument("--model-version", default="vlm", choices=["pipeline", "vlm", "MinerU-HTML"])
    precision_url.add_argument("--language", default="ch", help="解析语言，默认 ch")
    precision_url.add_argument("--page-ranges", default=None, help="精准接口页码范围，如 2,4-6")
    precision_url.add_argument("--data-id", default=None, help="业务数据 ID")
    precision_url.add_argument("--extra-format", action="append", choices=["docx", "html", "latex"])
    precision_url.add_argument("--enable-table", action=argparse.BooleanOptionalAction, default=True)
    precision_url.add_argument("--is-ocr", action=argparse.BooleanOptionalAction, default=False)
    precision_url.add_argument("--enable-formula", action=argparse.BooleanOptionalAction, default=True)
    precision_url.add_argument("--no-cache", action=argparse.BooleanOptionalAction, default=False)
    add_poll_args(precision_url)

    query_agent_parser = subparsers.add_parser("query-agent", help="查询轻量接口任务")
    query_agent_parser.add_argument("--task-id", required=True)
    query_agent_parser.add_argument("--download-markdown", action="store_true")
    query_agent_parser.add_argument("--output", default=None)

    query_precision_parser = subparsers.add_parser("query-precision", help="查询精准接口任务")
    query_precision_parser.add_argument("--task-id", required=True)
    query_precision_parser.add_argument("--token", default=None, help="MinerU token；也可用 MINERU_TOKEN")

    return parser


def main() -> int:
    parser = create_parser()
    args = parser.parse_args()

    parsed_base_url = urlparse(args.base_url)
    if parsed_base_url.scheme not in {"http", "https"} or not parsed_base_url.netloc:
        print(f"base-url 格式不正确: {args.base_url}", file=sys.stderr)
        return 2

    try:
        with requests.Session() as session:
            if args.command == "agent-url":
                task_id = agent_submit_url(session, args)
                args.task_id = task_id
                result = {"data": {"task_id": task_id}}
                if not args.no_poll:
                    result = poll_until_done(session, args, query_agent)
                print_result_hint(session, args, result)
                return 0

            if args.command == "agent-file":
                task_id = agent_submit_file(session, args)
                args.task_id = task_id
                result = {"data": {"task_id": task_id}}
                if not args.no_poll:
                    result = poll_until_done(session, args, query_agent)
                print_result_hint(session, args, result)
                return 0

            if args.command == "precision-url":
                task_id = precision_submit_url(session, args)
                args.task_id = task_id
                result = {"data": {"task_id": task_id}}
                if not args.no_poll:
                    result = poll_until_done(session, args, query_precision)
                print_result_hint(session, args, result)
                return 0

            if args.command == "query-agent":
                result = query_agent(session, args)
                pretty_print(result, "轻量接口查询结果")
                print_result_hint(session, args, result)
                return 0

            if args.command == "query-precision":
                result = query_precision(session, args)
                pretty_print(result, "精准接口查询结果")
                print_result_hint(session, args, result)
                return 0

    except MinerUApiError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except requests.RequestException as exc:
        print(f"下载结果失败: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
