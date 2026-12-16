"""``board_pins.h`` 宏解析器（纯确定性，不依赖编译器）。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DEFINE_RE = re.compile(
    r"^(?P<indent>[ \t]*)#[ \t]*define[ \t]+(?P<name>[A-Za-z_]\w*)(?P<rest>.*)$"
)
PAREN_VALUE_RE = re.compile(r"\(\s*(?:GPIO_NUM_)?(?P<number>\d+)\s*\)")
BARE_VALUE_RE = re.compile(r"(?:GPIO_NUM_)?(?P<number>\d+)")

GPIO_NUM_ENUM = "GPIO_NUM_"
STYLE_INTEGER = "integer"
STYLE_GPIO_NUM_ENUM = "gpio_num_enum"


@dataclass(frozen=True)
class MacroDefinition:
    """一条 ``#define`` 的解析结果。

    ``value_start`` / ``value_end`` 是**值数字 token 在 ``raw_line`` 内的 0 基列区间**
    （``raw_line[value_start:value_end]`` 恒等于 ``value_token``），补丁器只需替换这段
    字符即可保持原有括号、``GPIO_NUM_`` 前缀、对齐空白与行尾注释不变。
    """

    name: str
    value: int | None
    style: str | None
    line: int
    raw_line: str
    indent: str
    value_token: str | None = None
    value_start: int | None = None
    value_end: int | None = None
    trailing: str = ""
    trailing_comment: str | None = None

    @property
    def is_pin_macro(self) -> bool:
        """是否解析出了确定的引脚编号。"""
        return self.value is not None


@dataclass(frozen=True)
class HeaderDocument:
    """一个引脚头文件的完整解析结果（保留原始文本与换行风格）。"""

    path: Path | None
    text: str
    newline: str
    macros: tuple[MacroDefinition, ...]

    def lines(self) -> tuple[str, ...]:
        """按原文件切分为行（不含换行符，索引 0 对应第 1 行）。"""
        return tuple(self.text.splitlines())

    def pin_macros(self) -> tuple[MacroDefinition, ...]:
        """仅返回成功解析出引脚编号的宏（保持文件中出现顺序）。"""
        return tuple(macro for macro in self.macros if macro.is_pin_macro)

    def by_name(self) -> dict[str, MacroDefinition]:
        """宏名到定义的映射（同名宏保留首次出现）。"""
        mapping: dict[str, MacroDefinition] = {}
        for macro in self.macros:
            mapping.setdefault(macro.name, macro)
        return mapping


def detect_newline(text: str) -> str:
    """探测文本换行风格：``\\r\\n`` / ``\\r`` / ``\\n``。"""
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text:
        return "\r"
    return "\n"


def read_header_text(path: Path) -> str:
    """读取头文件文本（去 UTF-8 BOM；非 UTF-8 时替换解码，保证解析不中断）。"""
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def parse_header(path: Path) -> HeaderDocument:
    """解析磁盘上的 ``board_pins.h``。"""
    header_path = Path(path)
    if not header_path.is_file():
        raise FileNotFoundError(header_path.as_posix())
    return parse_header_text(read_header_text(header_path), source=header_path)


def parse_header_text(text: str, source: Path | None = None) -> HeaderDocument:
    """解析头文件文本内容。"""
    macros = tuple(
        macro
        for macro in (
            _parse_macro_line(raw_line, line_number)
            for line_number, raw_line in enumerate(text.splitlines(), start=1)
        )
        if macro is not None
    )
    return HeaderDocument(
        path=Path(source) if source is not None else None,
        text=text,
        newline=detect_newline(text),
        macros=macros,
    )


def _parse_macro_line(raw_line: str, line_number: int) -> MacroDefinition | None:
    match = DEFINE_RE.match(raw_line)
    if match is None:
        return None

    rest = match.group("rest")
    rest_start = match.start("rest")
    parsed = _parse_replacement(rest, rest_start)
    if parsed is None:
        return MacroDefinition(
            name=match.group("name"),
            value=None,
            style=None,
            line=line_number,
            raw_line=raw_line,
            indent=match.group("indent"),
        )

    value, style, token, start, end, trailing = parsed
    return MacroDefinition(
        name=match.group("name"),
        value=value,
        style=style,
        line=line_number,
        raw_line=raw_line,
        indent=match.group("indent"),
        value_token=token,
        value_start=start,
        value_end=end,
        trailing=trailing,
        trailing_comment=_comment_part(trailing),
    )


def _parse_replacement(
    rest: str,
    base: int,
) -> tuple[int, str, str, int, int, str] | None:
    """解析 ``#define`` 名称之后的替换文本，返回值与值 token 的列区间。"""
    position = _skip_blanks(rest, 0)
    if position >= len(rest):
        return None

    # 函数式宏（名称后紧跟 '(' 且中间无空白）一律不视为引脚值
    if position == 0 and rest[position] == "(":
        return None

    paren_match = PAREN_VALUE_RE.match(rest, position)
    if paren_match is not None:
        value = int(paren_match.group("number"))
        style = STYLE_GPIO_NUM_ENUM if GPIO_NUM_ENUM in paren_match.group(0) else STYLE_INTEGER
        start = base + paren_match.start("number")
        end = base + paren_match.end("number")
        return (
            value,
            style,
            paren_match.group("number"),
            start,
            end,
            rest[paren_match.end() :],
        )

    bare_match = BARE_VALUE_RE.match(rest, position)
    if bare_match is None:
        return None
    after = bare_match.end()
    if after < len(rest) and (rest[after].isalnum() or rest[after] == "_"):
        # 例如 `45MHz` / `45u`：不是干净的引脚编号 token
        return None
    value = int(bare_match.group("number"))
    style = STYLE_GPIO_NUM_ENUM if GPIO_NUM_ENUM in bare_match.group(0) else STYLE_INTEGER
    start = base + bare_match.start("number")
    end = base + bare_match.end("number")
    return value, style, bare_match.group("number"), start, end, rest[after:]


def _skip_blanks(text: str, position: int) -> int:
    while position < len(text) and text[position] in " \t":
        position += 1
    return position


def _comment_part(trailing: str) -> str | None:
    stripped = trailing.strip()
    if not stripped:
        return None
    if stripped.startswith(("//", "/*")):
        return stripped
    return None
