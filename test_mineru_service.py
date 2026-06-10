# -*- coding: utf-8 -*-
"""
MinerU 直连服务测试脚本
用于测试指定的 MinerU API 解析服务的可用性，计算解析耗时，并展示指定格式的解析结果。
"""

import os
import sys
import time
import json
import argparse
from pathlib import Path
import requests

# 默认配置
DEFAULT_URL = "http://58.199.250.168:2829/file_parse"
DEFAULT_TOKEN = "6gp7JlcEUPp3RUoBkq0hnLZRzTfJRDpwP3qkvsuG4"

def parse_args():
    parser = argparse.ArgumentParser(description="MinerU 服务接口测试脚本")
    parser.add_argument(
        "-f", "--file", 
        required=True, 
        help="待测试的本地文件路径 (通常是 PDF 或图片)"
    )
    parser.add_argument(
        "-u", "--url", 
        default=DEFAULT_URL, 
        help=f"MinerU 解析接口的完整 URL (默认: {DEFAULT_URL})"
    )
    parser.add_argument(
        "-t", "--token", 
        default=DEFAULT_TOKEN, 
        help=f"用于 Authorization 头部 Bearer Token (默认: {DEFAULT_TOKEN})"
    )
    parser.add_argument(
        "-m", "--mode", 
        choices=["auto", "ocr"],
        default="auto",
        help="识别模式: auto (智能解析) 或 ocr (强行OCR) (默认: auto)"
    )
    parser.add_argument(
        "-r", "--format", 
        choices=["compare", "md_content", "content_list", "middle_json", "all"], 
        default="compare", 
        help="输出结果的展示格式: compare (对比全部三种格式, 默认), md_content, content_list, middle_json, all"
    )
    parser.add_argument(
        "--formula-enable", 
        type=int, 
        choices=[0, 1], 
        default=1, 
        help="是否启用公式识别: 1 启用, 0 禁用 (默认: 1)"
    )
    parser.add_argument(
        "--table-enable", 
        type=int, 
        choices=[0, 1], 
        default=1, 
        help="是否启用表格识别: 1 启用, 0 禁用 (默认: 1)"
    )
    parser.add_argument(
        "--return-images", 
        type=int, 
        choices=[0, 1], 
        default=0, 
        help="是否返回图片 Base64 数据: 1 返回, 0 不返回 (默认: 0，不返回可以极大减小网络数据量)"
    )
    parser.add_argument(
        "-o", "--output-dir", 
        default=".", 
        help="解析结果的输出保存目录 (默认当前目录)"
    )
    return parser.parse_args()

def main():
    args = parse_args()
    
    file_path = Path(args.file)
    if not file_path.exists():
        print(f"[-] 错误: 本地文件不存在: {file_path}", file=sys.stderr)
        return 1
        
    file_size_mb = file_path.stat().st_size / (1024 * 1024)
    print(f"[*] 准备测试 MinerU 解析服务")
    print(f"    - 接口地址: {args.url}")
    print(f"    - 测试文件: {file_path.name} ({file_size_mb:.2f} MB)")
    print(f"    - 识别模式: {args.mode}")
    print(f"    - 期望格式: {args.format}")
    print(f"    - 其他配置: 公式={bool(args.formula_enable)}, 表格={bool(args.table_enable)}, 返回图片={bool(args.return_images)}")
    
    # 构造请求头
    headers = {}
    if args.token:
        headers["Authorization"] = f"Bearer {args.token}"
        
    # data 参数中布尔值以 Python 真实布尔值传递，在 multipart 中会自动转为 'True'/'False' 的文本字段
    data = {
        "parse_method": args.mode,
        "formula_enable": bool(args.formula_enable),
        "table_enable": bool(args.table_enable),
        "return_images": bool(args.return_images),
        # 选择 compare、content_list 或者是 all，就需要服务端返回 content_list
        "return_content_list": args.format in ("compare", "content_list", "all"),
        # 选择 compare、middle_json 或者是 all，就需要服务端返回 middle_json
        "return_middle_json": args.format in ("compare", "middle_json", "all")
    }
    
    print("[*] 正在发送解析请求并开始计时...")
    start_time = time.perf_counter()
    
    try:
        with open(file_path, "rb") as f:
            files = [("files", (file_path.name, f))]
            response = requests.post(
                args.url,
                files=files,
                data=data,
                headers=headers,
                timeout=600  # 设置 10 分钟超时时间
            )
            
        end_time = time.perf_counter()
        elapsed_time = end_time - start_time
        print(f"[+] 请求完成！用时: {elapsed_time:.3f} 秒")
        
        # 打印响应基本状态
        print(f"    - HTTP 状态码: {response.status_code}")
        
        if response.status_code != 200:
            print(f"[-] 请求异常，HTTP 状态码: {response.status_code}", file=sys.stderr)
            print(f"    响应内容: {response.text[:500]}", file=sys.stderr)
            return 1
            
        result_json = response.json()
        
        # 将原始响应结果保存到本地，便于深入调试
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        raw_output_path = output_dir / f"{file_path.stem}_raw_result.json"
        with open(raw_output_path, "w", encoding="utf-8") as rf:
            json.dump(result_json, rf, ensure_ascii=False, indent=2)
        print(f"[+] 原始 JSON 响应已保存至: {raw_output_path}")
        
        results = result_json.get("results", {})
        if not results:
            print("[-] 服务返回的 'results' 字段为空，可能解析失败。")
            return 1
            
        # 提取第一个结果 (MinerU 对上传的文件一般在 results 字典中以文件名或随机 hash 为 key)
        first_key = next(iter(results.keys()))
        doc_result = results[first_key]
        
        # 统一提取这三类数据
        md_content = doc_result.get("md_content") or doc_result.get("markdown") or ""
        
        content_list = doc_result.get("content_list", [])
        if isinstance(content_list, str):
            try:
                content_list = json.loads(content_list)
            except Exception:
                pass
                
        middle_json = doc_result.get("middle_json")
        if isinstance(middle_json, str):
            try:
                middle_json = json.loads(middle_json)
            except Exception:
                pass
        
        # 如果是 compare 模式，将三者全部输出并打印对比信息
        if args.format == "compare":
            print("\n" + "="*60)
            print("=== 三 种 格 式 对 比 输 出 栏 ===")
            print("="*60)
            
            # 1. md_content
            if md_content:
                md_output_path = output_dir / f"{file_path.stem}_parsed.md"
                with open(md_output_path, "w", encoding="utf-8") as mf:
                    mf.write(md_content)
                print(f"\n[1] md_content (完整 Markdown 文本格式):")
                print(f"    - 保存文件: {md_output_path}")
                print(f"    - 字符数:   {len(md_content)}")
                print(f"    - 预览前 400 字:")
                print("-" * 50)
                print(md_content[:400].strip())
                print("-" * 50)
            else:
                print(f"\n[1] md_content: 响应中未包含 Markdown 文本")
                
            # 2. content_list
            if content_list:
                cl_output_path = output_dir / f"{file_path.stem}_content_list.json"
                with open(cl_output_path, "w", encoding="utf-8") as clf:
                    json.dump(content_list, clf, ensure_ascii=False, indent=2)
                print(f"\n[2] content_list (分块内容列表格式):")
                print(f"    - 保存文件: {cl_output_path}")
                print(f"    - 分块总数: {len(content_list)}")
                print(f"    - 预览前 3 个分块:")
                print("-" * 50)
                for idx, item in enumerate(content_list[:3]):
                    item_type = item.get("type", "unknown")
                    text_preview = item.get("text", "")[:80].replace('\n', ' ')
                    print(f"      * 分块 [{idx + 1}] 类型: {item_type} | 预览: {text_preview}")
                print("-" * 50)
            else:
                print(f"\n[2] content_list: 响应中未包含分块数据 (请确认服务端是否支持)")
                
            # 3. middle_json
            if middle_json:
                middle_output_path = output_dir / f"{file_path.stem}_middle.json"
                with open(middle_output_path, "w", encoding="utf-8") as mjf:
                    json.dump(middle_json, mjf, ensure_ascii=False, indent=2)
                pdf_info = middle_json.get("pdf_info", [])
                print(f"\n[3] middle_json (中间件元数据 JSON 格式):")
                print(f"    - 保存文件: {middle_output_path}")
                print(f"    - PDF 页数: {len(pdf_info)}")
                print(f"    - 字段结构: {list(middle_json.keys())}")
                if pdf_info:
                    print(f"    - 第一页分析区块数: {len(pdf_info[0].get('preproc_blocks', []))}")
            else:
                print(f"\n[3] middle_json: 响应中未包含中间件元数据")
                
            print("\n" + "="*60)
            print("[+] 三种格式的文件已全部生成并导出完成！")
            print("="*60)
            
        # 否则按原本的单格式处理
        elif args.format == "md_content":
            if md_content:
                md_output_path = output_dir / f"{file_path.stem}_parsed.md"
                with open(md_output_path, "w", encoding="utf-8") as mf:
                    mf.write(md_content)
                print(f"[+] Markdown 结果已保存至: {md_output_path}")
                print("\n=== Markdown 预览 (前 800 个字符) ===")
                print(md_content[:800])
                if len(md_content) > 800:
                    print("... (余下内容已省略) ...")
            else:
                print("[-] 未在响应中找到 Markdown 内容")
                
        elif args.format == "content_list":
            print(f"[+] 获取到 content_list，项数: {len(content_list)}")
            print("\n=== content_list 预览 (前 5 项) ===")
            for idx, item in enumerate(content_list[:5]):
                item_type = item.get("type", "unknown")
                text_preview = item.get("text", "")[:100].replace('\n', ' ')
                print(f"  [{idx + 1}] 类型: {item_type} | 预览: {text_preview}")
            if len(content_list) > 5:
                print("  ...")
                
        elif args.format == "middle_json":
            if middle_json:
                middle_output_path = output_dir / f"{file_path.stem}_middle.json"
                with open(middle_output_path, "w", encoding="utf-8") as mjf:
                    json.dump(middle_json, mjf, ensure_ascii=False, indent=2)
                print(f"[+] Middle JSON 已保存至: {middle_output_path}")
                pdf_info = middle_json.get("pdf_info", [])
                print(f"    - PDF 页数: {len(pdf_info)}")
            else:
                print("[-] 未在响应中找到 middle_json 内容")
                
        elif args.format == "all":
            print("\n=== 原始 JSON 返回的顶级字段 ===")
            for k, v in result_json.items():
                if isinstance(v, dict):
                    print(f"  {k}: dict (keys: {list(v.keys())})")
                elif isinstance(v, list):
                    print(f"  {k}: list (length: {len(v)})")
                else:
                    print(f"  {k}: {type(v).__name__} = {v}")
            print("\n=== 文档解析结果字典的字段 ===")
            for k, v in doc_result.items():
                if isinstance(v, str):
                    print(f"  {k}: str (length: {len(v)}) - 预览: {v[:80]}...")
                elif isinstance(v, dict):
                    print(f"  {k}: dict (keys: {list(v.keys())})")
                elif isinstance(v, list):
                    print(f"  {k}: list (length: {len(v)})")
                else:
                    print(f"  {k}: {type(v).__name__}")
                    
    except requests.exceptions.Timeout:
        print("[-] 错误: 请求超时，MinerU 服务在限定时间内未响应", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[-] 错误: 发生异常: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
