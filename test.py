import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

# User requirement: don't print full tracebacks; show only the exception message.
sys.tracebacklimit = 0

WORKFLOW_ID = "1f28b461d3f94430bfcd9ec0f20b727c"
URL = "https://ai.xmrdx.cn/api/v2/workflow/invoke"

HEADERS = {
    "Content-Type": "application/json",
    "X-API-Key": "bk_D7uKrjoJIxeWCJvOt17KENBl5AheWwKUFSbYKxTfRKM",
}

TEXT_INPUT = """“现代化大公司创造出来的奴隶制形式令人非常惊奇。最好的奴隶就是你支付给他超额工资，让他意识到自己不值这个钱，同时又很害怕失去眼前的一切。”——纳西姆·塔勒布 《skin in the game》
Skin in the game 是假期读书中最深刻的一本，书名的含义是：赌局之中，自己下注。这是一个奇妙的人性，当人们敢于下注，利益相关的时候，说的话更加可信，因为他自己付出，和听众共担风险。比如销售卖货给你，他可以吹得天花乱坠，担无须承担任何风险，而名人不能随便带货，因为名誉会受损。共担风险四个字就是全书最重要的主题，也是贯穿人类社会的最重要的主题之一。
Skin in the game 完美解释了为什么 talk is cheap因为没有付出 skin 没有承担风险只是空谈而因为 coding 已经如此 cheap 也不算付出了 所以今天 code is cheap too文章也类似，AI 水的长文 is cheap too真正要承担风险，产出才有价值。要付出真金白银，付出时间，付出思考的东西才会被奖励，比如这篇手机打出来的文章
Skin in the game 还能推演出 OPC 模式的盲区。科斯定理认为企业的本质是替代市场： 由于搜寻信息、谈判、签约等交易成本存在，企业通过内部管理来组织生产，从而降低这些成本。
而 Agent 可以进一步降低成本，甚至连员工都不需要了，交易成本降低了，多人公司就没必要存在了。OPC 的叙事逻辑也建立在这上面。
但这里有个盲区：以为一个人加上 AI 加上外部合同就能解决一切。但没有人跟你共担风险。OPC 只是解决了能力问题，没解决信任问题和风险问题，这往往是能力之后公司要面对的真正难题。合同工不会跟你共担风险。他被高价者得到，关键时刻会消失。你需要他的时候他在服务别人。雇佣的本质是买确定性。你付月薪，买断的是"他随时在，他了解我的上下文，他不会跑"。这是一种古老的风险共担机制。代价是他的自由。合伙的本质是几个人把自己的命运押进同一个池子里。一起共担风险，但利益分配的机制又决定了，合伙的利益必须远远大于各自的利益才可以。所以合伙人要互补，要清晰地知道自己的优势劣势，这样才能在结构上长久。
很多人都把行为解读为理性感性激素之类，其实只有结构才是最核心的，结构是一切得以承成立的前提。结构是命运的河床
Skin in the game 写人性特别的真实。来看看这段话：我记得曾经有人问我为什么上班不系领带，在那个年代，这种行为相当于在第五大道上裸奔。“为了我的傲慢，为了我的审美，为了我的方便。”我通常都是这样回答的（但他们通常只记住了我的傲慢）。
如果你能给公司带来盈利，那么，你无论对老板多么无礼都可以。
我忍不住要告诉你们这个故事：有一次我收到一封信—“亲爱的塔勒布先生，我是你作品的忠实读者，我想给你提一个建议，像你这样的知识分子如果不说脏话，那么将会极大地提升你的影响力。”我的回复很简短：“滚。”
真实就是所有的礼貌和规矩在绝对利益面前都一文不值。
回到开头所讲的现代奴隶制，
阿伊卡寓言里面有一个非常著名的故事。故事讲的是有一只狗向它的亲戚狼炫耀自己豪华而舒服的生活，这差点儿就让狼动心加入它的行列了。狼最后做决定之前，问了这样一个问题：“你脖子上的项圈是干什么用的？”了解项圈的功能后，狼感到深深的恐惧：“你盘子里的食物，我什么都不要。”狼一边说一边逃跑了，直到现在都没有回心转意。
你愿意当狗还是当狼？
AI 照这么发展下去，这可能不是一个二选一的问题，每个人都要学会真实的交易，真实的共担风险。
未来可能没有太多当狗的机会。
狼群，很酷。"""


def invoke(payload, timeout):
    try:
        response = requests.post(URL, headers=HEADERS, json=payload, timeout=timeout)
    except requests.exceptions.RequestException as e:
        return {"ok": False, "status_code": None, "status_message": f"request error: {e}"}

    try:
        result = response.json()
    except ValueError:
        return {
            "ok": False,
            "status_code": response.status_code,
            "status_message": "non-JSON response",
            "raw_text": response.text,
        }

    if isinstance(result, dict) and "status_code" not in result:
        result["status_code"] = response.status_code
    return result


def require_data(result, step_label):
    if not isinstance(result, dict):
        return None, f"{step_label}返回不是JSON对象(dict)，实际类型: {type(result)}"
    if "data" in result:
        return result["data"], None
    return None, (
        f"{step_label}返回没有data，status_code={result.get('status_code')}, "
        f"status_message={result.get('status_message')}"
    )


def find_input_event(events):
    if not isinstance(events, list):
        return None
    for event in events:
        if isinstance(event, dict) and event.get("event") == "input":
            return event
    return None


def invoke_once(index, timeout):
    started_at = time.perf_counter()
    payload1 = {
        "workflow_id": WORKFLOW_ID,
        "stream": False,
    }

    result1 = invoke(payload1, timeout)
    data1, error = require_data(result1, "第一次")
    if error:
        return build_run_result(index, False, started_at, error, result1=result1)
    if not isinstance(data1, dict):
        return build_run_result(index, False, started_at, "第一次返回的data不是对象(dict)", result1=result1)

    session_id = data1.get("session_id")
    input_event = find_input_event(data1.get("events"))
    if not session_id:
        return build_run_result(index, False, started_at, "第一次返回的data里没有session_id", result1=result1)
    if input_event is None:
        return build_run_result(index, False, started_at, "第一次返回里没有input事件", session_id, result1)

    message_id = input_event.get("message_id")
    node_id = input_event.get("node_id")
    if not message_id or not node_id:
        return build_run_result(index, False, started_at, "input事件里缺少message_id或node_id", session_id, result1)

    payload2 = {
        "workflow_id": WORKFLOW_ID,
        "stream": False,
        "session_id": session_id,
        "message_id": message_id,
        "input": {
            node_id: {
                "category": "起一个标题",
                "text_input": TEXT_INPUT,
            }
        },
    }
    result2 = invoke(payload2, timeout)
    data2, error = require_data(result2, "第二次")
    if error:
        return build_run_result(index, False, started_at, error, session_id, result1, result2)

    return build_run_result(
        index=index,
        ok=True,
        started_at=started_at,
        error="",
        session_id=session_id,
        result1=result1,
        result2=result2,
        event_count=len(data2.get("events", [])) if isinstance(data2, dict) else None,
    )


def build_run_result(index, ok, started_at, error, session_id=None, result1=None, result2=None, event_count=None):
    return {
        "index": index,
        "ok": ok,
        "elapsed": time.perf_counter() - started_at,
        "session_id": session_id,
        "event_count": event_count,
        "error": error,
        "result1": result1,
        "result2": result2,
    }


def print_run_summary(item):
    status = "OK" if item["ok"] else "FAIL"
    message = (
        f"[{status}] #{item['index']} "
        f"耗时={item['elapsed']:.2f}s "
        f"session_id={item.get('session_id') or '-'}"
    )
    if item.get("event_count") is not None:
        message += f" events={item['event_count']}"
    if item.get("error"):
        message += f" error={item['error']}"
    print(message, flush=True)


def percentile(values, percent):
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * percent / 100))
    return ordered[index]


def run_pressure_test(total, concurrency, timeout, print_response):
    started_at = time.perf_counter()
    results = []
    max_workers = min(total, concurrency)

    print(f"开始压测：total={total}, concurrency={max_workers}, timeout={timeout}s")
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(invoke_once, index, timeout) for index in range(1, total + 1)]
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print_run_summary(item)
            if print_response:
                print(json.dumps({"result1": item["result1"], "result2": item["result2"]}, ensure_ascii=False, indent=2))

    elapsed = time.perf_counter() - started_at
    success = [item for item in results if item["ok"]]
    failed = [item for item in results if not item["ok"]]
    durations = [item["elapsed"] for item in results]

    print("\n压测汇总：")
    print(f"总请求轮次: {len(results)}")
    print(f"成功: {len(success)}")
    print(f"失败: {len(failed)}")
    print(f"总耗时: {elapsed:.2f}s")
    print(f"吞吐: {len(results) / elapsed:.2f} workflow/s" if elapsed else "吞吐: -")
    if durations:
        print(f"平均耗时: {statistics.mean(durations):.2f}s")
        print(f"最小耗时: {min(durations):.2f}s")
        print(f"最大耗时: {max(durations):.2f}s")
        print(f"P50耗时: {percentile(durations, 50):.2f}s")
        print(f"P95耗时: {percentile(durations, 95):.2f}s")

    if failed:
        print("\n失败明细：")
        for item in sorted(failed, key=lambda value: value["index"]):
            print(f"#{item['index']} {item['error']}")


def parse_args():
    parser = argparse.ArgumentParser(description="并发压测 workflow invoke 接口")
    parser.add_argument("--total", type=int, default=10, help="总调用轮次，默认 10")
    parser.add_argument("--concurrency", type=int, default=5, help="并发数，默认 5")
    parser.add_argument("--timeout", type=int, default=120, help="单个HTTP请求超时时间，默认 120 秒")
    parser.add_argument("--print-response", action="store_true", help="打印每轮完整响应")
    args = parser.parse_args()

    if args.total <= 0:
        parser.error("--total 必须大于 0")
    if args.concurrency <= 0:
        parser.error("--concurrency 必须大于 0")
    if args.timeout <= 0:
        parser.error("--timeout 必须大于 0")
    return args


if __name__ == "__main__":
    options = parse_args()
    run_pressure_test(options.total, options.concurrency, options.timeout, options.print_response)
