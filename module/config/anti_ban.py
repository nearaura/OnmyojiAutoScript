# This Python file uses the following encoding: utf-8
"""防风控作息看守器: 睡眠窗 / 每日活跃上限 / 强制长休息, 由 Script 持有。"""
from datetime import datetime, timedelta
from random import Random


class AntiBanGuard:
    def __init__(self, profile='') -> None:
        self.profile = profile
        self.reset()

    def reset(self) -> None:
        self._active_date = None
        self._active_seconds_today = 0.0
        self._rest_until = None

    @staticmethod
    def _next_time_point(now: datetime, end) -> datetime:
        candidate = now.replace(hour=end.hour, minute=end.minute, second=end.second, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    def _roll_day(self, today) -> None:
        if self._active_date != today:
            self._active_date = today
            self._active_seconds_today = 0.0

    def record_active(self, seconds: float) -> None:
        self._roll_day(datetime.now().date())
        self._active_seconds_today += seconds

    def after_sleep(self, when: datetime, config) -> datetime:
        """只检查计划时间，不提前更新每日活跃计数。"""
        if not config.enable or config.sleep_start == config.sleep_end:
            return when
        # 以原定入睡日期为准，跨午夜、重载配置和预热检查均使用同一组偏移。
        start = datetime.combine(when.date(), config.sleep_start, tzinfo=when.tzinfo)
        if start > when:
            start -= timedelta(days=1)
        end = self._next_time_point(start, config.sleep_end)
        duration = int((end - start).total_seconds())
        limit = min(getattr(config, 'sleep_delay_minutes', 0) * 60,
                    duration - 1, 86400 - duration - 1)
        if limit > 0:
            rng = Random(f'{self.profile}/{start.date()}')
            start += timedelta(seconds=rng.randint(0, limit))
            end += timedelta(seconds=rng.randint(0, limit))
        if start <= when < end:
            return end
        return when

    def wake_time(self, now: datetime, config):
        if not config.enable:
            return None
        end = self.after_sleep(now, config)
        wake = end if end > now else None
        limit = config.daily_active_limit.total_seconds()
        if limit > 0:
            self._roll_day(now.date())
            if self._rest_until and now < self._rest_until:
                wake = max(wake, self._rest_until) if wake else self._rest_until
            elif self._active_seconds_today >= limit:
                self._rest_until = now + config.long_rest_duration
                self._active_seconds_today = 0.0
                wake = max(wake, self._rest_until) if wake else self._rest_until
        return wake
