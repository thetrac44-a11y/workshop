"""
tools.py – Định nghĩa các Công cụ (Tool Calling) cho AI Assistant
================================================================
Module này chứa:
  1. Định nghĩa schema JSON của từng tool (dùng cho LLM)
  2. Hàm thực thi thực tế của từng tool
  3. Router để map tool_name → hàm thực thi

Các Tool hiện có:
  - get_weather(location): Lấy thời tiết theo thành phố
  - calculate(expression): Tính toán biểu thức toán học
  - search_knowledge_base(query): Tìm kiếm trong ChromaDB
"""

import os
import math
import json
import httpx
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# ────────────────────────────────────────────────────────────
#  TOOL SCHEMAS – Dùng để gửi cho LLM (OpenAI function format)
# ────────────────────────────────────────────────────────────

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_current_weather",
            "description": (
                "Lấy thông tin thời tiết hiện tại của một thành phố hoặc địa điểm. "
                "Sử dụng khi user hỏi về thời tiết, nhiệt độ, mưa, gió, v.v."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "Tên thành phố hoặc địa điểm, ví dụ: 'Hà Nội', 'TP.HCM', 'Đà Nẵng', 'London'",
                    },
                    "unit": {
                        "type": "string",
                        "enum": ["celsius", "fahrenheit"],
                        "description": "Đơn vị nhiệt độ. Mặc định là celsius.",
                    },
                },
                "required": ["location"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_expression",
            "description": (
                "Tính toán biểu thức toán học. Hỗ trợ các phép tính cơ bản (+, -, *, /), "
                "lũy thừa (**), căn bậc hai (sqrt), sin, cos, tan, log, pi, e. "
                "Sử dụng khi user cần tính toán số học chính xác."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "Biểu thức toán học cần tính, ví dụ: '2 + 3 * 4', 'sqrt(144)', 'sin(pi/2)'",
                    }
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": (
                "Tìm kiếm thông tin trong cơ sở tri thức nội bộ (tài liệu PDF đã được index). "
                "Sử dụng khi user hỏi về chính sách công ty, quy định nội bộ, hoặc thông tin "
                "từ tài liệu đã upload."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Câu truy vấn tìm kiếm bằng tiếng Việt hoặc tiếng Anh",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Số lượng kết quả trả về (mặc định 4)",
                        "default": 4,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_datetime",
            "description": "Lấy ngày giờ hiện tại. Sử dụng khi user hỏi về thời gian hiện tại.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
]


# ────────────────────────────────────────────────────────────
#  TOOL IMPLEMENTATIONS – Hàm thực thi thực tế
# ────────────────────────────────────────────────────────────


async def get_weather(location: str, unit: str = "celsius") -> dict:
    """
    Lấy thời tiết hiện tại từ Open-Meteo API (miễn phí, không cần API key).
    Fallback về dữ liệu mock nếu gặp lỗi.
    """
    # Danh sách tọa độ thành phố Việt Nam + quốc tế thường gặp
    CITY_COORDS = {
        "hà nội": (21.0285, 105.8542),
        "hanoi": (21.0285, 105.8542),
        "ha noi": (21.0285, 105.8542),
        "tp.hcm": (10.8231, 106.6297),
        "hồ chí minh": (10.8231, 106.6297),
        "ho chi minh": (10.8231, 106.6297),
        "sài gòn": (10.8231, 106.6297),
        "saigon": (10.8231, 106.6297),
        "đà nẵng": (16.0544, 108.2022),
        "da nang": (16.0544, 108.2022),
        "cần thơ": (10.0452, 105.7469),
        "can tho": (10.0452, 105.7469),
        "hải phòng": (20.8449, 106.6881),
        "hai phong": (20.8449, 106.6881),
        "london": (51.5074, -0.1278),
        "paris": (48.8566, 2.3522),
        "tokyo": (35.6762, 139.6503),
        "new york": (40.7128, -74.0060),
        "singapore": (1.3521, 103.8198),
        "bangkok": (13.7563, 100.5018),
    }

    loc_key = location.lower().strip()
    coords = CITY_COORDS.get(loc_key)

    if not coords:
        # Nếu không tìm thấy → trả về mock data có ghi chú
        return {
            "location": location,
            "note": "Không tìm thấy tọa độ, đây là dữ liệu ước tính",
            "temperature": 28,
            "unit": unit,
            "condition": "Trời quang, ít mây",
            "humidity": 70,
            "wind_speed": 12,
            "feels_like": 30,
        }

    lat, lon = coords
    unit_param = "celsius" if unit == "celsius" else "fahrenheit"

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,apparent_temperature",
                    "temperature_unit": unit_param,
                    "wind_speed_unit": "kmh",
                    "timezone": "auto",
                },
            )
            data = resp.json()
            current = data.get("current", {})

            weather_codes = {
                0: "Trời quang", 1: "Chủ yếu quang", 2: "Có mây rải rác",
                3: "Trời âm u", 45: "Sương mù", 48: "Sương mù đóng băng",
                51: "Mưa phùn nhẹ", 53: "Mưa phùn vừa", 55: "Mưa phùn dày",
                61: "Mưa nhỏ", 63: "Mưa vừa", 65: "Mưa to",
                80: "Mưa rào nhẹ", 81: "Mưa rào vừa", 82: "Mưa rào mạnh",
                95: "Giông bão", 99: "Giông bão kèm mưa đá",
            }
            code = current.get("weather_code", 0)
            condition = weather_codes.get(code, f"Code {code}")

            return {
                "location": location,
                "temperature": round(current.get("temperature_2m", 0), 1),
                "unit": unit,
                "condition": condition,
                "humidity": current.get("relative_humidity_2m", 0),
                "wind_speed": round(current.get("wind_speed_10m", 0), 1),
                "feels_like": round(current.get("apparent_temperature", 0), 1),
                "source": "Open-Meteo API",
            }
    except Exception as e:
        return {
            "location": location,
            "error": str(e),
            "temperature": 27,
            "unit": unit,
            "condition": "Không thể lấy dữ liệu thời tiết",
        }


def calculate(expression: str) -> dict:
    """
    Tính toán biểu thức toán học an toàn.
    Chỉ cho phép các hàm/hằng số toán học, KHÔNG eval code tùy ý.
    """
    # Whitelist các ký tự và hàm được phép
    allowed_names = {
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "log": math.log,
        "log10": math.log10,
        "log2": math.log2,
        "abs": abs,
        "round": round,
        "floor": math.floor,
        "ceil": math.ceil,
        "pi": math.pi,
        "e": math.e,
        "pow": pow,
        "exp": math.exp,
        "factorial": math.factorial,
        "gcd": math.gcd,
    }

    try:
        # Làm sạch biểu thức
        clean_expr = expression.replace("^", "**").strip()

        # Kiểm tra ký tự nguy hiểm
        import re
        if re.search(r"[a-zA-Z_][a-zA-Z_0-9]*\s*\(", clean_expr):
            # Có function call → kiểm tra whitelist
            for match in re.finditer(r"([a-zA-Z_][a-zA-Z_0-9]*)\s*\(", clean_expr):
                func_name = match.group(1)
                if func_name not in allowed_names:
                    return {"error": f"Hàm '{func_name}' không được phép. Chỉ hỗ trợ: {list(allowed_names.keys())}"}

        result = eval(clean_expr, {"__builtins__": {}}, allowed_names)

        # Format kết quả
        if isinstance(result, float):
            if result == int(result) and abs(result) < 1e15:
                result = int(result)
            else:
                result = round(result, 10)

        return {
            "expression": expression,
            "result": result,
            "formatted": f"{expression} = {result}",
        }
    except ZeroDivisionError:
        return {"expression": expression, "error": "Lỗi: Chia cho 0"}
    except Exception as ex:
        return {"expression": expression, "error": f"Lỗi tính toán: {str(ex)}"}


def get_current_datetime() -> dict:
    """Trả về ngày giờ hiện tại."""
    now = datetime.now()
    return {
        "datetime": now.isoformat(),
        "date": now.strftime("%d/%m/%Y"),
        "time": now.strftime("%H:%M:%S"),
        "weekday": ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"][now.weekday()],
        "timestamp": int(now.timestamp()),
    }


# ────────────────────────────────────────────────────────────
#  TOOL ROUTER – Map tool_name → function
# ────────────────────────────────────────────────────────────

async def execute_tool(tool_name: str, tool_args: dict) -> str:
    """
    Nhận tool_name và arguments từ LLM, thực thi hàm tương ứng,
    trả về kết quả dưới dạng JSON string.
    """
    try:
        # Support cả tên workshop (get_current_weather) và tên ngắn (get_weather)
        if tool_name in ("get_weather", "get_current_weather"):
            result = await get_weather(**tool_args)

        elif tool_name in ("calculate", "calculate_expression"):
            result = calculate(**tool_args)

        elif tool_name == "get_current_datetime":
            result = get_current_datetime()

        elif tool_name == "search_knowledge_base":
            from rag_engine import query_knowledge_base
            result = await query_knowledge_base(**tool_args)

        else:
            result = {"error": f"Tool '{tool_name}' không tồn tại"}

        return json.dumps(result, ensure_ascii=False, indent=2)

    except Exception as e:
        return json.dumps({"error": f"Lỗi khi thực thi tool {tool_name}: {str(e)}"}, ensure_ascii=False)
