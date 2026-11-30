"""Built-in tools that need no credentials."""

from __future__ import annotations

import ast
import operator
from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from app.tools.base import Integration, Tool, ToolContext, ToolError


class TimeInput(BaseModel):
    timezone: str = Field("UTC", description="IANA time zone, e.g. Europe/Oslo", max_length=64)


def current_time(_: ToolContext, args: TimeInput) -> dict[str, str]:
    try:
        tz = ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolError(f"Unknown time zone: {args.timezone}") from exc
    now = datetime.now(UTC).astimezone(tz)
    return {"timezone": args.timezone, "iso": now.isoformat(timespec="seconds"), "weekday": now.strftime("%A")}


class CalcInput(BaseModel):
    expression: str = Field(description="Arithmetic expression using + - * / ** % ( ) and numbers", max_length=200)


_OPS: dict[type, Callable[..., float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval(node: ast.AST) -> float:
    """Safe arithmetic evaluator: no names, calls or attributes, bounded exponents."""
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
            raise ToolError("Exponent too large")
        try:
            return float(_OPS[type(node.op)](left, right))
        except ZeroDivisionError as exc:
            raise ToolError("Division by zero") from exc
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return float(_OPS[type(node.op)](_eval(node.operand)))
    raise ToolError("Only numbers and arithmetic operators are allowed")


def calculator(_: ToolContext, args: CalcInput) -> dict[str, float | str]:
    try:
        tree = ast.parse(args.expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError("Invalid expression") from exc
    result = _eval(tree)
    return {"expression": args.expression, "result": int(result) if result.is_integer() else round(result, 10)}


BUILTIN = Integration(
    id="builtin",
    name="Built-in",
    description="Utility tools that run locally and need no account.",
    tools=[
        Tool("get_current_time", "Get the current date and time in a time zone.", TimeInput, current_time),
        Tool("calculator", "Evaluate an arithmetic expression exactly. Use for any math.", CalcInput, calculator),
    ],
)
