"""固件引脚头解析层（Layer 3）：ESP-IDF ``board_pins.h`` 宏解析。

对应 ``docs/INTERFACES.md`` §6「``include/`` 固件头文件宏约定与补丁规范」：
支持 ``#define PIN_STATUS_LED 45`` / ``(45)`` / ``GPIO_NUM_45`` / ``(GPIO_NUM_45)``
四种写法，并保留**行号、原始行文本、缩进、值 token 的精确列区间与行尾注释**，
为 Phase 2 的最小侵入 Unified Diff 补丁提供无歧义的替换锚点。
"""

from __future__ import annotations

from .parser import (
    HeaderDocument,
    MacroDefinition,
    parse_header,
    parse_header_text,
    read_header_text,
)
from .patcher import HeaderPatch, MacroChange, build_header_patch
from .verifier import (
    ResolvedVerifier,
    ToolchainUnavailableError,
    VerificationResult,
    resolve_verifier,
    run_verification,
)

__all__ = [
    "HeaderDocument",
    "HeaderPatch",
    "MacroChange",
    "MacroDefinition",
    "ResolvedVerifier",
    "ToolchainUnavailableError",
    "VerificationResult",
    "build_header_patch",
    "parse_header",
    "parse_header_text",
    "read_header_text",
    "resolve_verifier",
    "run_verification",
]
