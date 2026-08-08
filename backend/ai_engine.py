"""
ai_engine.py – AI Core Engine với ReAct Loop & SSE Streaming
=============================================================
Module này triển khai vòng lặp ReAct (Reasoning + Acting):

  Loop:
    1. Nhận prompt + history + context
    2. Gửi cho LLM (GPT-4o / Claude)
    3. Nếu LLM quyết định gọi tool → thực thi tool → gửi kết quả lại LLM
    4. Nếu LLM trả lời trực tiếp → stream về client qua SSE
    5. Lặp lại cho đến khi LLM không gọi tool nữa (max 5 vòng)

Stream Format (SSE):
  data: {"type": "text", "content": "..."}
  data: {"type": "tool_call", "name": "get_weather", "args": {...}}
  data: {"type": "tool_result", "name": "get_weather", "result": {...}}
  data: {"type": "done"}
  data: {"type": "error", "message": "..."}
"""

import os
import json
import asyncio
from typing import AsyncGenerator, Optional
from dotenv import load_dotenv

from tools import TOOL_SCHEMAS, execute_tool

load_dotenv()

# ────────────────────────────────────────────────────────────
#  CONFIG
# ────────────────────────────────────────────────────────────

LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
MAX_TOOL_ITERATIONS = 5  # So vong lap ReAct toi da

SYSTEM_PROMPT = """Bạn là một AI Assistant thông minh và thân thiện, được xây dựng trong Workshop "Build Your Own AI Assistant".

Bạn có khả năng:
🌤️  Tra cứu thời tiết thực tế theo địa điểm
🧮  Tính toán toán học chính xác
📚  Tìm kiếm trong cơ sở tri thức nội bộ (tài liệu PDF)
🕒  Xem ngày giờ hiện tại

Hướng dẫn:
- Luôn trả lời bằng tiếng Việt trừ khi user yêu cầu ngôn ngữ khác
- Khi cần thông tin thực tế (thời tiết, tính toán), hãy dùng tool tương ứng
- Trả lời rõ ràng, ngắn gọn và hữu ích
- Nếu không chắc, hãy nói thật và đề xuất cách tìm kiếm thêm
- Sau khi dùng tool, tổng hợp kết quả thành câu trả lời tự nhiên, dễ hiểu"""


# ────────────────────────────────────────────────────────────
#  SSE EVENT HELPERS
# ────────────────────────────────────────────────────────────


def sse_event(data: dict) -> str:
    """Format một SSE event từ dict."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


# ────────────────────────────────────────────────────────────
#  OPENAI ENGINE
# ────────────────────────────────────────────────────────────


async def run_openai_react_stream(
    messages: list[dict],
    page_context: Optional[dict] = None,
) -> AsyncGenerator[str, None]:
    """
    Chạy ReAct loop với OpenAI API, yield SSE events.
    """
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=OPENAI_API_KEY)

    # Inject page context vào system prompt nếu có
    system_content = SYSTEM_PROMPT
    if page_context:
        system_content += f"\n\n📍 Context trang hiện tại:\n- URL: {page_context.get('url', 'N/A')}\n- Tiêu đề: {page_context.get('title', 'N/A')}"

    working_messages = [{"role": "system", "content": system_content}] + messages

    for iteration in range(MAX_TOOL_ITERATIONS):
        try:
            # Gọi LLM với streaming
            stream = await client.chat.completions.create(
                model=LLM_MODEL,
                messages=working_messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                stream=True,
                max_tokens=2048,
                temperature=0.7,
            )

            # Collect streaming response
            full_content = ""
            tool_calls_buffer = {}
            finish_reason = None

            async for chunk in stream:
                delta = chunk.choices[0].delta if chunk.choices else None
                if delta is None:
                    continue

                finish_reason = chunk.choices[0].finish_reason

                # Text content streaming
                if delta.content:
                    full_content += delta.content
                    yield sse_event({"type": "text_delta", "content": delta.content})

                # Tool call accumulation
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_buffer:
                            tool_calls_buffer[idx] = {
                                "id": tc.id or "",
                                "name": tc.function.name if tc.function else "",
                                "args_str": "",
                            }
                        if tc.id:
                            tool_calls_buffer[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls_buffer[idx]["name"] = tc.function.name
                            if tc.function.arguments:
                                tool_calls_buffer[idx]["args_str"] += tc.function.arguments

            # Nếu không có tool calls → done
            if finish_reason != "tool_calls" or not tool_calls_buffer:
                yield sse_event({"type": "done"})
                return

            # Có tool calls → thực thi và tiếp tục loop
            assistant_tool_calls = []
            for idx in sorted(tool_calls_buffer.keys()):
                tc = tool_calls_buffer[idx]
                try:
                    args = json.loads(tc["args_str"]) if tc["args_str"] else {}
                except json.JSONDecodeError:
                    args = {}

                assistant_tool_calls.append({
                    "id": tc["id"],
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["args_str"]},
                })

                # Notify client về tool call
                yield sse_event({
                    "type": "tool_call",
                    "name": tc["name"],
                    "args": args,
                    "call_id": tc["id"],
                })

                # Thực thi tool
                result_str = await execute_tool(tc["name"], args)

                # Notify client về kết quả
                try:
                    result_data = json.loads(result_str)
                except Exception:
                    result_data = {"raw": result_str}

                yield sse_event({
                    "type": "tool_result",
                    "name": tc["name"],
                    "result": result_data,
                    "call_id": tc["id"],
                })

                # Thêm tool result vào messages
                working_messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result_str,
                })

            # Thêm assistant message với tool calls vào history
            working_messages.append({
                "role": "assistant",
                "content": full_content or None,
                "tool_calls": assistant_tool_calls,
            })

        except Exception as e:
            yield sse_event({"type": "error", "message": str(e)})
            return

    yield sse_event({"type": "error", "message": "Đạt giới hạn vòng lặp ReAct tối đa."})


# ────────────────────────────────────────────────────────────
#  CLAUDE ENGINE (Anthropic)
# ────────────────────────────────────────────────────────────


async def run_claude_react_stream(
    messages: list[dict],
    page_context: Optional[dict] = None,
) -> AsyncGenerator[str, None]:
    """
    Chạy ReAct loop với Anthropic Claude API, yield SSE events.
    """
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

    # Convert OpenAI tool schemas → Anthropic format
    claude_tools = []
    for schema in TOOL_SCHEMAS:
        fn = schema["function"]
        claude_tools.append({
            "name": fn["name"],
            "description": fn["description"],
            "input_schema": fn["parameters"],
        })

    system_content = SYSTEM_PROMPT
    if page_context:
        system_content += f"\n\n📍 Context trang hiện tại:\n- URL: {page_context.get('url', 'N/A')}\n- Tiêu đề: {page_context.get('title', 'N/A')}"

    # Convert messages format
    working_messages = []
    for msg in messages:
        if msg["role"] in ("user", "assistant"):
            working_messages.append({"role": msg["role"], "content": msg["content"]})

    for iteration in range(MAX_TOOL_ITERATIONS):
        try:
            response_text = ""
            tool_uses = []

            async with client.messages.stream(
                model=LLM_MODEL,
                system=system_content,
                messages=working_messages,
                tools=claude_tools,
                max_tokens=2048,
            ) as stream:
                async for event in stream:
                    if hasattr(event, "type"):
                        if event.type == "content_block_delta":
                            if hasattr(event.delta, "text"):
                                response_text += event.delta.text
                                yield sse_event({"type": "text_delta", "content": event.delta.text})
                        elif event.type == "content_block_start":
                            if hasattr(event.content_block, "type") and event.content_block.type == "tool_use":
                                tool_uses.append({
                                    "id": event.content_block.id,
                                    "name": event.content_block.name,
                                    "input": {},
                                })
                        elif event.type == "content_block_delta":
                            if hasattr(event.delta, "partial_json") and tool_uses:
                                # Accumulate tool input JSON
                                pass

                final_message = await stream.get_final_message()

            if not tool_uses or final_message.stop_reason != "tool_use":
                yield sse_event({"type": "done"})
                return

            # Xử lý tool calls
            working_messages.append({"role": "assistant", "content": response_text or "Using tools..."})

            tool_results_content = []
            for tu in final_message.content:
                if hasattr(tu, "type") and tu.type == "tool_use":
                    args = tu.input if hasattr(tu, "input") else {}

                    yield sse_event({"type": "tool_call", "name": tu.name, "args": args, "call_id": tu.id})
                    result_str = await execute_tool(tu.name, args)

                    try:
                        result_data = json.loads(result_str)
                    except Exception:
                        result_data = {"raw": result_str}

                    yield sse_event({"type": "tool_result", "name": tu.name, "result": result_data, "call_id": tu.id})

                    tool_results_content.append({
                        "type": "tool_result",
                        "tool_use_id": tu.id,
                        "content": result_str,
                    })

            working_messages.append({"role": "user", "content": tool_results_content})

        except Exception as e:
            yield sse_event({"type": "error", "message": str(e)})
            return

    yield sse_event({"type": "error", "message": "Đạt giới hạn vòng lặp ReAct tối đa."})

# ────────────────────────────────────────────────────────────
#  GROQ ENGINE (Llama / Mixtral via Groq Cloud)
# ────────────────────────────────────────────────────────────


async def run_groq_react_stream(
    messages: list[dict],
    model: str,
    page_context=None,
) -> AsyncGenerator[str, None]:
    """
    Chay ReAct loop voi Groq API (OpenAI-compatible format).
    Ho tro: llama-3.3-70b-versatile, llama-3.1-8b-instant, mixtral-8x7b-32768
    """
    from groq import AsyncGroq

    client = AsyncGroq(api_key=GROQ_API_KEY)

    system_content = SYSTEM_PROMPT
    if page_context:
        system_content += f"\n\nContext trang hien tai:\n- URL: {page_context.get('url', 'N/A')}\n- Tieu de: {page_context.get('title', 'N/A')}"

    working_messages = [{"role": "system", "content": system_content}] + messages

    for iteration in range(MAX_TOOL_ITERATIONS):
        try:
            stream = await client.chat.completions.create(
                model=model,
                messages=working_messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                stream=True,
                max_tokens=2048,
                temperature=0.7,
            )

            full_content = ""
            tool_calls_buffer = {}
            finish_reason = None

            async for chunk in stream:
                choice = chunk.choices[0] if chunk.choices else None
                if not choice:
                    continue

                delta = choice.delta
                finish_reason = choice.finish_reason

                if delta.content:
                    full_content += delta.content
                    yield sse_event({"type": "text_delta", "content": delta.content})

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_buffer:
                            tool_calls_buffer[idx] = {
                                "id": tc.id or "",
                                "name": tc.function.name if tc.function else "",
                                "args_str": "",
                            }
                        if tc.id:
                            tool_calls_buffer[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls_buffer[idx]["name"] = tc.function.name
                            if tc.function.arguments:
                                tool_calls_buffer[idx]["args_str"] += tc.function.arguments

            if finish_reason != "tool_calls" or not tool_calls_buffer:
                yield sse_event({"type": "done"})
                return

            assistant_tool_calls = []
            for idx in sorted(tool_calls_buffer.keys()):
                tc = tool_calls_buffer[idx]
                try:
                    args = json.loads(tc["args_str"]) if tc["args_str"] else {}
                except json.JSONDecodeError:
                    args = {}

                assistant_tool_calls.append({
                    "id": tc["id"],
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["args_str"]},
                })

                yield sse_event({"type": "tool_call", "name": tc["name"], "args": args, "call_id": tc["id"]})

                result_str = await execute_tool(tc["name"], args)
                try:
                    result_data = json.loads(result_str)
                except Exception:
                    result_data = {"raw": result_str}

                yield sse_event({"type": "tool_result", "name": tc["name"], "result": result_data, "call_id": tc["id"]})

                working_messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result_str,
                })

            working_messages.append({
                "role": "assistant",
                "content": full_content or None,
                "tool_calls": assistant_tool_calls,
            })

        except Exception as e:
            yield sse_event({"type": "error", "message": str(e)})
            return

    yield sse_event({"type": "error", "message": "Dat gioi han vong lap ReAct toi da."})




async def run_ai_stream(
    messages: list[dict],
    model: Optional[str] = None,
    page_context: Optional[dict] = None,
) -> AsyncGenerator[str, None]:
    """
    Entry point chinh. Tu dong chon engine dua tren model name.
    - groq / llama / mixtral  → Groq Engine (mien phi)
    - claude                  → Anthropic Engine
    - gpt / openai            → OpenAI Engine (mac dinh)
    """
    effective_model = model or LLM_MODEL

    if any(k in effective_model.lower() for k in ("llama", "mixtral", "groq", "gemma", "qwen")):
        gen = run_groq_react_stream(messages, effective_model, page_context)
    elif "claude" in effective_model.lower():
        gen = run_claude_react_stream(messages, page_context)
    else:
        gen = run_openai_react_stream(messages, page_context)

    async for event in gen:
        yield event
