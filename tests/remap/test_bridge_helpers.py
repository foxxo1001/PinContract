"""``src/tools/lceda/bridge.py`` 纯几何/增量归因辅助函数的最小回归测试（T3.2 真机修复沉淀）。"""

from __future__ import annotations

import itertools

from src.tools.lceda.bridge import (
    _CollectObstacles,
    _drc_unexpected,
    _erc_unexpected,
    _orthogonal_route,
    _wire_points,
)


def test_wire_points_accepts_flat_and_nested_4_1_128_forms():
    assert _wire_points([0, 0, 10, 0]) == [[0.0, 0.0], [10.0, 0.0]]
    assert _wire_points([[0, 0], [10, 0]]) == [[0.0, 0.0], [10.0, 0.0]]
    assert _wire_points(None) == []


def test_orthogonal_route_is_orthogonal_and_avoids_pin_and_bbox():
    obstacles = _CollectObstacles(
        pins=[(20.0, 5.0)],  # 直连线 (0,0)->(40,5) 若为斜线会被拒绝；L 形需避开该脚
        wire_segments=[],
        bboxes=[(25.0, 35.0, -5.0, 10.0)],
    )
    route = _orthogonal_route((0.0, 0.0), (40.0, 5.0), obstacles)
    assert route is not None and route[0] == [0.0, 0.0] and route[-1] == [40.0, 5.0]
    for a, b in itertools.pairwise(route):
        assert a[0] == b[0] or a[1] == b[1]  # 每段必须水平或垂直
    # 路径不应穿过任一障碍点/内部（仅端点附近可能贴合）；逐段采样验证
    for a, b in itertools.pairwise(route):
        steps = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 1))
        for i in range(steps + 1):
            t = i / steps
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t
            assert not (abs(x - 20.0) <= 1.0 and abs(y - 5.0) <= 1.0)
            assert not (25.0 < x < 35.0 and -5.0 < y < 10.0)


def test_erc_unexpected_only_allows_old_pin_floating_group_change():
    before = [
        {"type": "warn", "rule": "CHECKFLOATPIN", "primitives": [
            {"primitiveId": "p2", "sheet": "s", "designator": "U1", "name": "2"},
            {"primitiveId": "p5", "sheet": "s", "designator": "U1", "name": "5"},
        ]},
        {"type": "warn", "rule": "SHOWDANDLING", "primitives": [{"primitiveId": "x", "name": "$1N1"}]},
    ]
    after = [
        {"type": "warn", "rule": "CHECKFLOATPIN", "primitives": [
            {"primitiveId": "p4", "sheet": "s", "designator": "U1", "name": "4"},
            {"primitiveId": "p5", "sheet": "s", "designator": "U1", "name": "5"},
        ]},
        {"type": "warn", "rule": "SHOWDANDLING", "primitives": [{"primitiveId": "x", "name": "$1N1"}]},
    ]
    assert _erc_unexpected(after, before, "U1", "4") == []
    # 若旧脚不是 4，则该新增悬空脚算非预期
    unexpected = _erc_unexpected(after, before, "U1", "99")
    assert len(unexpected) == 1 and unexpected[0]["name"] == "4"


def test_drc_unexpected_filters_signal_net_and_pin_pad_only():
    state_after = {
        "pcbState": {
            "pads": [
                {"primitiveId": "pad-old", "designator": "U1", "pad": "4", "net": ""},
                {"primitiveId": "pad-new", "designator": "U1", "pad": "38", "net": "LED_STAT"},
                {"primitiveId": "pad-other", "designator": "R9", "pad": "1", "net": "GND"},
            ],
            "lines": [{"primitiveId": "line-sig", "net": "LED_STAT"}],
        }
    }
    before = [{"ruleName": "Common", "errorType": "No Connection", "obj1": "pad-old"}]
    after = [
        {"ruleName": "Common", "errorType": "No Connection", "obj1": "pad-old"},  # 已有
        {"ruleName": "Common", "errorType": "No Connection", "obj1": "pad-new"},  # 新脚入网未布线（预期）
        {"ruleName": "Common", "errorType": "No Connection", "obj1": "line-sig"},  # 信号网络残线（预期）
    ]
    assert _drc_unexpected(after, before, state_after, "LED_STAT", "U1", "4", "38") == []
    with_unrelated = after + [
        {"ruleName": "Safe Spacing", "errorType": "Short", "obj1": "pad-other", "obj2": "line-other"}
    ]
    unexpected = _drc_unexpected(with_unrelated, before, state_after, "LED_STAT", "U1", "4", "38")
    assert len(unexpected) == 1 and unexpected[0]["obj1"] == "pad-other"
    # 真实电气冲突（Short/Clearance）即使挂在目标信号网络上也不得被当作预期吞掉
    short_on_signal = after + [
        {"ruleName": "copperThickness1oz", "errorType": "Short", "obj1": "pad-new", "obj2": "line-sig"}
    ]
    unexpected = _drc_unexpected(short_on_signal, before, state_after, "LED_STAT", "U1", "4", "38")
    assert len(unexpected) == 1 and unexpected[0]["errorType"] == "Short"


def test_collect_obstacles_ignores_same_net_wire_segments():
    disc = {
        "parts": {"U1": {"pins": [{"x": 0, "y": 0}, {"x": 10, "y": 0}]}},
        "wireInfo": [
            {"id": "w-same", "net": "LED_STAT", "line": [[5, -5], [5, 5]]},
            {"id": "w-other", "net": "OTHER", "line": [[7, -5], [7, 5]]},
        ],
    }
    obstacles = _CollectObstacles.from_disc(
        disc, start=(0.0, 0.0), end=(10.0, 0.0), ignore_net="LED_STAT"
    )
    assert len(obstacles.wire_segments) == 1
    assert obstacles.wire_segments[0][0] == (7.0, -5.0)
