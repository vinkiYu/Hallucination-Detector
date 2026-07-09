# -*- coding: utf-8 -*-
"""
DeepSeek LLM 客户端（纯标准库 urllib 实现，零第三方依赖）
========================================================
为什么不用 openai SDK：见 AGENT.md 变更#1（环境代理异常导致 pip 失败，
已验证 urllib 可直连 DeepSeek OpenAI 兼容接口）。
"""
import json
import os
import socket
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed


# 项目根目录 = llm_client.py 所在 src/ 的上一级（不依赖 CWD）
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_env(env_path=None):
    """手动读取 .env（替代 python-dotenv）。支持简单 KEY=VALUE。
    env_path 默认为项目根目录下的 .env，不依赖当前工作目录。
    """
    if env_path is None:
        env_path = os.path.join(_PROJECT_ROOT, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip()
            # 不覆盖已存在的环境变量（命令行优先）
            if k not in os.environ:
                os.environ[k] = v


# 启动时加载
_load_env()

API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
ENDPOINT = BASE_URL.rstrip("/") + "/v1/chat/completions"


class LLMError(Exception):
    pass


def chat(messages, temperature=0.0, max_tokens=1024, timeout=45, retries=3):
    """
    调用 DeepSeek chat completion。

    Args:
        messages: [{"role": "system"|"user"|"assistant", "content": "..."}]
        temperature: 采样温度
        max_tokens: 最大输出
        timeout: 单次请求超时(秒)，超时即重试
        retries: 失败重试次数（指数退避）
    Returns:
        str: assistant 回复文本
    """
    if not API_KEY:
        raise LLMError("DEEPSEEK_API_KEY 未设置，请检查 .env 文件")

    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": "Bearer " + API_KEY,
        "Content-Type": "application/json",
    }

    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(ENDPOINT, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
            obj = json.loads(body)
            return obj["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_err = LLMError(f"HTTP {e.code}: {err_body[:300]}")
            if e.code == 429 or e.code >= 500:
                time.sleep(2 ** attempt)
                continue
            raise last_err
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as e:
            last_err = LLMError(f"{type(e).__name__}: {e}")
            time.sleep(2 ** attempt)
            continue
    raise last_err if last_err else LLMError("未知调用失败")


def chat_json(messages, temperature=0.0, max_tokens=1024, timeout=60, retries=3):
    """
    调用并尝试把返回解析成 JSON。
    优先尝试 json.loads，失败则用正则提取首个 {...} 块再解析。
    Returns: (parsed_obj_or_None, raw_text)
    """
    import re
    raw = chat(messages, temperature=temperature, max_tokens=max_tokens,
               timeout=timeout, retries=retries)
    raw = raw.strip()
    # 去掉可能的 ```json 代码块包裹
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        return json.loads(raw), raw
    except json.JSONDecodeError:
        # 尝试提取第一个 {...}
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0)), raw
            except json.JSONDecodeError:
                pass
    return None, raw


# ============================== 并发批量调用 ==============================

def chat_json_batch(tasks, max_workers=8, on_done=None):
    """
    并发批量调用 chat_json，显著提升吞吐（实测并发8 = 6倍加速）。

    Args:
        tasks: list of dict，每个 dict 是一次调用的参数，形如：
               {"key": 唯一标识, "messages": [...], "temperature":0.3, "max_tokens":80, ...}
        max_workers: 并发度（DeepSeek 实测 8 并发无限流）
        on_done: 回调(key, result_or_None, error_or_None)，每完成一个调用触发
    Returns:
        dict: {task_key: {"obj": parsed_or_None, "raw": raw_text, "error": str_or_None}}
    """
    results = {}

    def _worker(task):
        key = task["key"]
        try:
            obj, raw = chat_json(
                task["messages"],
                temperature=task.get("temperature", 0.0),
                max_tokens=task.get("max_tokens", 1024),
                timeout=task.get("timeout", 45),
                retries=task.get("retries", 3),
            )
            return key, {"obj": obj, "raw": raw, "error": None}
        except Exception as e:
            return key, {"obj": None, "raw": "", "error": f"{type(e).__name__}: {e}"}

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(_worker, t): t for t in tasks}
        for fut in as_completed(futures):
            key, res = fut.result()
            results[key] = res
            if on_done:
                on_done(key, res["obj"], res["error"])
    return results


if __name__ == "__main__":
    # 联通性自测
    print("API_KEY 是否加载:", bool(API_KEY), "(前6位:", API_KEY[:6] + "...)" if API_KEY else "")
    print("调用测试:")
    t0 = time.time()
    out, raw = chat_json([
        {"role": "system", "content": "你是一个 JSON 生成器，只输出合法 JSON。"},
        {"role": "user", "content": '输出 {"status":"ok","model":"deepseek"}'},
    ], max_tokens=50)
    print("解析结果:", out)
    print("耗时: %.2fs" % (time.time() - t0))
