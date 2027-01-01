"""A stateless subset of the Anthropic Messages API for the local stack."""

import asyncio
import json
import socket
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

# No top-level domain: fixtures and recordings must not look like real addresses.
HR = "hr@xinghe"
INVITE = {
    "id": "invite",
    "thread": "interview",
    "from": HR,
    "date": "2026-01-05T09:00:00+08:00",
    "subject": "Interview invitation from Xinghe",
    "body": "We'd like to meet you on Friday at 10 AM Singapore time. Can you join us?",
}

LONG = """# Preparing for the Xinghe interview

The team has suggested **Friday at 10 AM Singapore time**. Keep the invitation
open while you check your calendar. Leave fifteen minutes before the call to
test the link and put your notes in order.

## Pick two examples

1. A project where you had to make a decision with incomplete information.
2. A production incident where your first explanation turned out to be wrong.

For each story, start with what the user noticed. Explain how you reproduced
the issue, which other explanations you tested, and what convinced you to
make a change. End with the measurement you used to check the outcome.

## A short exercise

Suppose the interviewer gives you a stream of updates and asks how to resume
after a disconnect. Start with the smallest example you can run.

```python
def resume(events, cursor):
    for event in events:
        if event["id"] > cursor:
            yield event
            cursor = event["id"]
```

Try an empty stream, two consecutive updates and a duplicate. Then discuss
what happens if the connection drops before the consumer saves its cursor.

## Questions for the team

- What would a successful first month look like?
- How does the team decide which reliability work to prioritize?
- Can you describe a recent change that came from customer feedback?

## After the call

Write down the next step and who owns it while you still remember the details.
If the team promised a date, put a reminder on your calendar for the following
working day. Keep any follow-up short and refer to a specific part of the conversation.
"""
SLOW = "".join(
    f"Step {i:02d} of 20. The stream is still open. You can steer, cancel, or reconnect while this reply arrives.\n"
    for i in range(1, 21)
)


@dataclass(frozen=True)
class Text:
    value: str
    width: int = 4


@dataclass(frozen=True)
class Tool:
    name: str
    arguments: dict[str, Any]


READ = (
    Tool("mail_search", {"query": HR}),
    Tool("mail_read", {"id": INVITE["id"]}),
)
SEND = Tool(
    "mail_send",
    {
        "to": HR,
        "subject": "Re: " + INVITE["subject"],
        "body": "Thank you for the invitation. Friday at 10 AM Singapore time works for me.",
    },
)
ZHOU = "zhou@lab"
# Called together in one reply; the step is over when every bot has answered.
HANDOUT = tuple(
    Tool("delegate", {"to": bot, "task": task, "wait": True})
    for bot, task in {
        "calendar": "查周五下午哪段空着。",
        "research": "找周老师最近发的论文，附上出处。",
        "mail": "写一封约周五下午见面的邮件草稿。",
    }.items()
)
LETTER = Tool(
    "mail_send",
    {
        "to": ZHOU,
        "subject": "约周五下午聊聊合作",
        "body": "周老师好，\n想约您周五下午 3 点聊聊合作的事，大概一小时。您看方便吗？",
    },
)
type Step = Tool | tuple[Tool, ...] | Text | None
SCENARIOS: dict[str, tuple[Step, ...]] = {
    "长": (Text(LONG, 12),),
    "工具": (
        *READ,
        Text("Xinghe invited you to an interview on Friday at 10 AM Singapore time."),
    ),
    "审批": (*READ, SEND, Text(f"Sent your interview confirmation to {HR}.")),
    "失败": (None,),
    "慢": (Text(SLOW),),
    "哪段空着": (Text("周五下午 3 点到 5 点空着。"),),
    "发的论文": (Text("上个月发了一篇，讲怎么共享数据。"),),
    "邮件草稿": (Text("约时间的邮件写好了，定在下午 3 点。"),),
    "帮我准备": (HANDOUT, LETTER, Text("发出去了。等周老师回信。")),
}


def decide(messages: list[dict[str, Any]]) -> Step:
    """Resume the first matching script using only results since the last owner text."""
    owner = ""
    calls: dict[str, str] = {}
    results: dict[str, dict[str, Any]] = {}
    for message in messages:
        for block in message["content"]:
            match message["role"], block["type"]:
                case "user", "text":
                    # Bud prepends clock and recall blocks before the owner's text.
                    owner = block["text"]
                    calls.clear()
                    results.clear()
                case "assistant", "tool_use":
                    calls[block["id"]] = block["name"]
                case "user", "tool_result":
                    if name := calls.get(block["tool_use_id"]):
                        results[name] = block

    if owner.startswith(
        ("你是 Bud，给一个人设计", "你正在本机 Bud", "你为一次多人共同费用")
    ):
        return _page(owner)
    for keyword, steps in SCENARIOS.items():
        if keyword not in owner:
            continue
        for step in steps:
            if isinstance(step, tuple):
                if step[0].name not in results:
                    return step
                continue
            if not isinstance(step, Tool) or step.name not in results:
                return step
            result = results[step.name]
            if result.get("is_error"):
                if step.name == "mail_send" and result["content"] == "Approval denied":
                    return Text("You denied the request. No email was sent.")
                return Text(f"{step.name} did not complete: {result['content']}.")
            if step.name == "mail_send" and result["content"] == "Confirmed by owner":
                return Text(
                    "You confirmed the email was sent. I did not send it again."
                )
    return Text(f"Received: {owner[:20]}")


def _page(prompt: str) -> Text:
    try:
        task = json.loads(prompt.splitlines()[-1])
    except ValueError:
        return Text("请提供页面资料。")
    if "这次任务" in task:
        return Text(
            json.dumps(
                {"answer": "已核对本次问题。请确认下一步安排。"}, ensure_ascii=False
            ),
            256,
        )
    if "表头" in task:
        return Text('{"clarify":"请确认由谁统一收退。"}', 256)
    goal = task["主人目标"]
    rows = []
    for source in task["本次材料"]:
        text = source["text"][:240]
        rows.append(
            {
                "id": source["id"],
                "label": source["name"][:120],
                "text": text,
                "refs": [{"source": source["id"], "quote": text[:60]}],
            }
        )
    answer = {
        "title": goal[:60],
        "summary": (task["主人后续交代"] or [goal])[-1][:400],
        "sections": [
            {
                "id": "materials",
                "kind": "note",
                "title": "整理结果",
                "rows": rows or [{"id": "goal", "text": goal}],
            },
            {
                "id": "todo",
                "kind": "checklist",
                "title": "下一步",
                "rows": [{"id": "review", "text": "核对资料和安排"}],
            },
        ],
    }
    return Text(json.dumps(answer, ensure_ascii=False), 512)


def _sse(kind: str, **fields: object) -> str:
    data = json.dumps({"type": kind, **fields}, ensure_ascii=False)
    return f"event: {kind}\ndata: {data}\n\n"


async def _stream(
    step: Tool | tuple[Tool, ...] | Text, count: int
) -> AsyncIterator[str]:
    usage = {"input_tokens": 128 + 32 * count, "cache_read_input_tokens": 512}
    yield _sse("message_start", message={"usage": usage})
    index = 0
    if not isinstance(step, Text):
        value = ""
        calls = step if isinstance(step, tuple) else (step,)
        for index, call in enumerate(calls):
            suffix = f"_{index}" if index else ""
            content = {
                "type": "tool_use",
                "name": call.name,
                "id": f"call_{count}{suffix}",
                "input": {},
            }
            arguments = json.dumps(call.arguments)
            value += arguments
            yield _sse("content_block_start", index=index, content_block=content)
            yield _sse(
                "content_block_delta",
                index=index,
                delta={"type": "input_json_delta", "partial_json": arguments},
            )
            if index < len(calls) - 1:
                yield _sse("content_block_stop", index=index)
        reason = "tool_use"
    else:
        value = step.value
        yield _sse(
            "content_block_start", index=0, content_block={"type": "text", "text": ""}
        )
        for i in range(0, len(value), step.width):
            yield _sse(
                "content_block_delta",
                index=0,
                delta={"type": "text_delta", "text": value[i : i + step.width]},
            )
            await asyncio.sleep(0.04)
        reason = "end_turn"
    yield _sse("content_block_stop", index=index)
    yield _sse(
        "message_delta",
        delta={"stop_reason": reason},
        usage={"output_tokens": (len(value) + 3) // 4},
    )
    yield _sse("message_stop")


async def _messages(request: Request) -> Response:
    messages = (await request.json())["messages"]
    step = decide(messages)
    if step is None:
        return JSONResponse(
            {
                "error": {
                    "type": "invalid_request_error",
                    "message": "Simulated rejection",
                }
            },
            status_code=400,
        )
    return StreamingResponse(
        _stream(step, len(messages)), media_type="text/event-stream"
    )


if __name__ == "__main__":
    app = Starlette(routes=[Route("/v1/messages", _messages, methods=["POST"])])
    config = uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1)
    with socket.socket(fileno=int(sys.argv[1])) as listener:
        asyncio.run(uvicorn.Server(config).serve([listener]))
