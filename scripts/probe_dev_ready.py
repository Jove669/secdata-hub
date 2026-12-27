"""由 docker exec 送到指定 backend 内执行，仅输出固定的就绪结果。"""

import http.client
import json
import signal


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def classify(status: int, body: bytes) -> str:
    payload = json.loads(body.decode("utf8"), object_pairs_hook=unique_fields)
    if not isinstance(payload, dict) or set(payload) != {"status", "dependencies"}:
        raise ValueError
    checks = payload["dependencies"]
    if not isinstance(checks, dict) or set(checks) != {"postgres", "redis"}:
        raise ValueError
    for item in checks.values():
        if not isinstance(item, dict) or set(item) != {"ok", "detail"}:
            raise ValueError
        # Python 中 1 == True。契约只接受 JSON 布尔值，不能用普通真值判断代替。
        if type(item["ok"]) is not bool:
            raise ValueError
        expected = "ok" if item["ok"] else "unavailable"
        if item["detail"] != expected:
            raise ValueError
    ready = all(item["ok"] for item in checks.values())
    if status == 200 and payload["status"] == "ready" and ready:
        return "ready"
    if status == 503 and payload["status"] == "not_ready" and not ready:
        return "retry"
    raise ValueError


def probe() -> str:
    # 固定容器回环地址。HTTPConnection 不跟随重定向，也不使用宿主代理。
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=3)
    try:
        connection.request("GET", "/readyz")
        response = connection.getresponse()
        headers = response.headers
        # 本项目 FastAPI 探针返回定长 JSON。冲突的头或截断的正文不能证明应用就绪。
        lengths = headers.get_all("Content-Length", [])
        if (
            response.status not in (200, 503)
            or len(headers.get_all("Content-Type", [])) != 1
            or headers.get_content_type() != "application/json"
            or "Transfer-Encoding" in headers
            or len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdigit()
            or not 0 < int(lengths[0]) <= 4096
        ):
            raise ValueError
        body = response.read(4097)
        if len(body) != int(lengths[0]) or response.length != 0:
            raise ValueError
        return classify(response.status, body)
    except (ConnectionRefusedError, TimeoutError):
        return "retry"
    finally:
        connection.close()


if __name__ == "__main__":
    # Linux 容器内也限制总耗时，防止宿主停止等待后探测进程仍持续读取。
    signal.alarm(3)
    try:
        print(probe())
    except Exception:
        # 原始响应及异常均不得打印到终端。
        print("invalid")
