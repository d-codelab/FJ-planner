"""路径层接口壳子。

当前只提供固定时长和简单可达判断，不做真实路径计算。
规划器通过 PathService.estimate(MoveRequest) 调用；路径层不保存状态，
路径预留由规划器写入 state.path_reservations，回溯时随 state 回滚。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PositionOccupancy:
    position_id: str
    aircraft_id: str | None
    aircraft_type: str | None
    aircraft_size: str | None
    wing_state: str | None
    heading: float | None = None


@dataclass(frozen=True)
class PathReservation:
    request_id: str
    segment_id: str
    start: float
    end: float
    move_mode: str
    aircraft_id: str
    footprint: tuple[str, ...] = ()


@dataclass(frozen=True)
class ZoneClosure:
    zone_id: str
    start: float
    end: float
    reason: str


@dataclass(frozen=True)
class MoveRequest:
    request_id: str
    layout_version: str

    move_mode: str
    from_pos: str
    to_pos: str

    aircraft_id: str
    aircraft_type: str
    aircraft_size: str
    wing_state: str

    earliest_start: float
    latest_end: float | None = None

    tug_type: str | None = None
    tug_count: int = 0

    occupied_positions: tuple[PositionOccupancy, ...] = ()
    path_reservations: tuple[PathReservation, ...] = ()
    zone_closures: tuple[ZoneClosure, ...] = ()


@dataclass(frozen=True)
class PathSegment:
    segment_id: str
    enter_time: float
    exit_time: float
    capacity: int = 1
    footprint: tuple[str, ...] = ()


@dataclass(frozen=True)
class PathConflict:
    segment_id: str
    start: float
    end: float
    blocked_by: str
    reason: str


@dataclass(frozen=True)
class MoveResult:
    feasible: bool
    duration: float
    path: tuple[str, ...]
    segments: tuple[PathSegment, ...]
    earliest_start: float | None = None
    conflicts: tuple[PathConflict, ...] = ()
    reason: str = ''
    layout_version: str = ''


class PathService(Protocol):
    def estimate(self, request: MoveRequest) -> MoveResult:
        ...


class FixedPathService:
    """固定时长、简单可达判断的路径层壳子。

    - 不做几何路径计算；
    - 默认所有 from/to 都可达；
    - 可以通过 unreachable_pairs 人为配置不可达点对，方便测试回溯。
    """

    DEFAULT_DURATIONS = {
        'self': 180,
        'tow': 600,
        'elevator': 60,
        'hangar': 60,
    }

    def __init__(self, durations=None, unreachable_pairs=None):
        self.durations = dict(self.DEFAULT_DURATIONS)
        if durations:
            self.durations.update(durations)
        self.unreachable_pairs = set(unreachable_pairs or ())

    def estimate(self, request: MoveRequest) -> MoveResult:
        duration = self.durations.get(request.move_mode)
        if duration is None:
            return MoveResult(
                feasible=False,
                duration=0.0,
                path=(),
                segments=(),
                reason='unknown move_mode: %s' % request.move_mode,
                layout_version=request.layout_version,
            )

        if not request.from_pos or not request.to_pos:
            return MoveResult(
                feasible=False,
                duration=0.0,
                path=(),
                segments=(),
                reason='from/to is empty',
                layout_version=request.layout_version,
            )

        if (request.from_pos, request.to_pos) in self.unreachable_pairs:
            return MoveResult(
                feasible=False,
                duration=0.0,
                path=(),
                segments=(),
                reason='unreachable: %s -> %s' % (request.from_pos, request.to_pos),
                layout_version=request.layout_version,
            )

        duration = float(duration)
        start = float(request.earliest_start)
        segment_id = 'ROUTE:%s->%s' % (request.from_pos, request.to_pos)
        segment = PathSegment(
            segment_id=segment_id,
            enter_time=start,
            exit_time=start + duration,
            capacity=1,
            footprint=(request.aircraft_id,),
        )

        return MoveResult(
            feasible=True,
            duration=duration,
            path=(request.from_pos, request.to_pos),
            segments=(segment,),
            layout_version=request.layout_version,
        )
