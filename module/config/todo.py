"""Daily and weekly checklist shared by the scheduler and OASX."""
import json
from datetime import datetime, timedelta
from module.config.utils import convert_to_underscore, server_time_offset


# OASX can replace its translation cache at startup. Board labels are server-owned.
TASK_LABELS = {
    'DailyTrifles': '每日琐事', 'AreaBoss': '地域鬼王', 'GoldYoukai': '金币妖怪',
    'ExperienceYoukai': '经验妖怪', 'Nian': '年兽', 'TalismanPass': '花合战',
    'DemonEncounter': '逢魔之时', 'Pets': '宠物喂养', 'SoulsTidy': '御魂整理',
    'Delegation': '式神委派', 'WantedQuests': '悬赏封印', 'Tako': '石距',
    'AutoCheckinBigGod': '大神签到', 'TrueOrochi': '真八岐大蛇', 'RichMan': '大富翁',
    'Secret': '秘闻副本', 'WeeklyTrifles': '每周琐事', 'MysteryShop': '神秘商店',
    'Duel': '斗技', 'RealmRaid': '个人突破', 'RyouToppa': '寮突破',
    'KekkaiActivation': '结界挂卡', 'KekkaiUtilize': '结界蹭卡',
    'CollectiveMissions': '集体任务', 'Hunt': '狩猎战', 'Dokan': '道馆',
    'SixRealms': '六道之门', 'BondlingFairyland': '契灵之境', 'DemonRetreat': '首领退治',
    'GuildBanquet': '寮宴会', 'AbyssShadows': '狭间暗域',
}

BOARD_NAME = '日常与周常'
SECTIONS = {'daily': '今日日常', 'weekly': '本周周常'}


EXTRA = {
    'daily': ('RealmRaid', 'RyouToppa', 'KekkaiActivation', 'KekkaiUtilize',
              'CollectiveMissions', 'Hunt', 'Dokan'),
    'weekly': ('SixRealms', 'BondlingFairyland', 'DemonRetreat'),
}
def periods(now=None):
    day = (now or (datetime.now() - server_time_offset())).date()
    return day.isoformat(), (day - timedelta(days=day.weekday())).isoformat()


class TodoBoard:
    def _todo_tasks(self, key, day):
        tasks = list(self.menu['Daily Task' if key == 'daily' else 'Weekly Task'])
        tasks.extend(EXTRA[key])
        if key == 'daily':
            weekday = datetime.fromisoformat(day).weekday()
            if weekday >= 4:
                tasks.append('AbyssShadows')
            banquet = self.model.guild_banquet.guild_banquet_time
            if '星期' + '一二三四五六日'[weekday] in (banquet.day_1, banquet.day_2):
                tasks.append('GuildBanquet')
        return tasks

    def record_todo_completion(self, task, completed_at=None, count=1):
        day, week = periods(completed_at)
        if task in self._todo_tasks('daily', day):
            key, stamp = 'day', day
        elif task in self._todo_tasks('weekly', day):
            key, stamp = 'week', week
        else:
            return

        # 结界蹭卡按成功放入式神的次数累计，当天按国服日期重置。
        if task == 'KekkaiUtilize':
            try:
                increment = int(count)
            except (TypeError, ValueError):
                increment = 0
            if increment <= 0:
                return
            previous = self.model.todo_completion.get(task, {})
            previous_count = previous.get('count', 0) if previous.get('day') == day else 0
            try:
                previous_count = int(previous_count)
            except (TypeError, ValueError):
                previous_count = 0
            self.model.todo_completion = {
                **self.model.todo_completion,
                task: {'day': day, 'count': previous_count + increment},
            }
            return

        if self.model.todo_completion.get(task, {}).get(key) != stamp:
            self.model.todo_completion = {**self.model.todo_completion, task: {key: stamp}}

    def gui_todo_status(self):
        return json.dumps(self.todo_status(), ensure_ascii=False)

    def todo_status(self):
        day, week = periods()
        result = {'date': day, 'week_start': week}
        for key, field, stamp in [('daily', 'day', day), ('weekly', 'week', week)]:
            items = []
            for task in self._todo_tasks(key, day):
                model = getattr(self.model, convert_to_underscore(task), None)
                if not getattr(getattr(model, 'scheduler', None), 'enable', False):
                    continue
                completion = self.model.todo_completion.get(task, {})
                utilize_count = 0
                if task == 'KekkaiUtilize':
                    utilize_count = completion.get('count', 0) if completion.get('day') == day else 0
                    try:
                        utilize_count = int(utilize_count)
                    except (TypeError, ValueError):
                        utilize_count = 0
                    done = utilize_count > 0
                else:
                    done = completion.get(field) == stamp
                title = TASK_LABELS.get(task, '未命名任务')
                if task == 'Hunt':
                    title = '狩猎战 · ' + ('麒麟' if datetime.fromisoformat(day).weekday() < 4 else '阴界之门')
                item = dict(task_id=task, title=title, completed=done)
                if task == 'KekkaiUtilize':
                    item['count'] = utilize_count
                items.append(item)
            count = sum(i['completed'] for i in items)
            result[key] = dict(total=len(items), enabled=len(items),
                               completed=count, pending=len(items)-count,
                               items=sorted(items, key=lambda i: i['completed']))
        return result

    def todo_args(self):
        status = self.todo_status()
        result = {}
        for key, period in [('daily', 'date'), ('weekly', 'week_start')]:
            group = status[key]
            summary = (f"✅ {group['completed']}/{group['total']} 已完成    ❌ {group['pending']} 未完成"
                       if group['total'] else '暂无已启用任务')
            rows = [dict(name='完成统计', title='完成统计', type='string', default=summary,
                         value=summary, description=f"国服 {status[period]} 起 · 仅统计已启用任务")]
            for item in group['items']:
                if item['task_id'] == 'KekkaiUtilize':
                    state = f"已蹭卡 {item.get('count', 0)} 次"
                else:
                    state = '✅ 已完成' if item['completed'] else '❌ 未完成'
                rows.append(dict(name=item['title'], title=item['title'], type='string',
                                 default=state, value=state))
            result[SECTIONS[key]] = rows
        return result
