"""T2.1 · ``board_pins.h`` 最小侵入 Unified Diff 补丁生成器。"""

from __future__ import annotations

import pytest

from src.tools.contract.errors import InvalidArgumentError
from src.tools.firmware.parser import parse_header_text
from src.tools.firmware.patcher import build_header_patch

HEADER_TEXT = """#ifndef __BOARD_PINS_H__
#define __BOARD_PINS_H__

// 注释块不应被改动
#define PIN_STATUS_LED      4               // GPIO4  -> R8 -> D1
#define PIN_UART_TX         GPIO_NUM_17     // UART1 TX -> J2.2
#define PIN_USER_BUTTON     (14)            /* 低有效 */
#define PIN_SYS_CLK         45000000        // 非引脚宏，不应改动

#endif
"""


def test_patch_replaces_only_number_token_and_keeps_style_and_comments():
    header = parse_header_text(HEADER_TEXT)
    patch = build_header_patch(
        header,
        {"PIN_STATUS_LED": 12, "PIN_UART_TX": 18, "PIN_USER_BUTTON": 13},
        display_file="firmware/main/board_pins.h",
    )

    assert patch.hunks_count >= 1
    lines = patch.patched_text.splitlines()
    assert "#define PIN_STATUS_LED      12               // GPIO4  -> R8 -> D1" in lines
    assert "#define PIN_UART_TX         GPIO_NUM_18     // UART1 TX -> J2.2" in lines
    assert "#define PIN_USER_BUTTON     (13)            /* 低有效 */" in lines
    assert "#define PIN_SYS_CLK         45000000        // 非引脚宏，不应改动" in lines
    assert "--- a/firmware/main/board_pins.h" in patch.unified_diff
    assert "+++ b/firmware/main/board_pins.h" in patch.unified_diff
    assert "-" + "#define PIN_STATUS_LED      4" in patch.unified_diff
    assert "+" + "#define PIN_STATUS_LED      12" in patch.unified_diff
    assert patch.changes[0].macro == "PIN_STATUS_LED" and patch.changes[0].old_value == 4


def test_patch_preserves_crlf_and_bom_flag():
    crlf = HEADER_TEXT.replace("\n", "\r\n")
    header = parse_header_text(crlf)
    patch = build_header_patch(
        header, {"PIN_STATUS_LED": 5}, display_file="board_pins.h", has_bom=True
    )
    assert "\r\n" in patch.patched_text and "\n" not in patch.patched_text.replace("\r\n", "")
    assert patch.has_bom is True


def test_unchanged_value_produces_empty_diff():
    header = parse_header_text(HEADER_TEXT)
    patch = build_header_patch(header, {"PIN_STATUS_LED": 4}, display_file="board_pins.h")
    assert patch.unified_diff == "" and patch.hunks_count == 0 and patch.changes == ()


def test_invalid_macro_or_range_is_rejected():
    header = parse_header_text(HEADER_TEXT)
    with pytest.raises(InvalidArgumentError):
        build_header_patch(header, {"PIN_MISSING": 4}, display_file="board_pins.h")
    with pytest.raises(InvalidArgumentError):
        build_header_patch(header, {"PIN_SYS_CLK": 4}, display_file="board_pins.h")
    with pytest.raises(InvalidArgumentError):
        build_header_patch(header, {"PIN_STATUS_LED": 99}, display_file="board_pins.h")
