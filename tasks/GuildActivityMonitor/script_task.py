import hashlib
import re
import time
from datetime import datetime, timedelta

from module.base.timer import Timer
from module.exception import TaskEnd
from module.logger import logger
from tasks.GameUi.game_ui import GameUi
from tasks.GameUi.page import page_main
from tasks.GuildActivityMonitor.assets import GuildActivityMonitorAssets


class ScriptTask(GameUi, GuildActivityMonitorAssets):

    def run(self):
        """阴阳寮活动监控主函数"""
        if not self.check_run_days():
            raise TaskEnd('GuildActivityMonitor')
        self.goto_page(page_main)
        keyword_map = self.build_keyword_map()
        self.monitor_activities(keyword_map)

    def check_run_days(self) -> bool:
        """检查今天是否在运行日期内，设置下次运行时间"""
        monitor_config = self.config.guild_activity_monitor.guild_activity_monitor_combat_time
        now = datetime.now()
        today = now.weekday() + 1
        run_days = sorted({day for day in map(int, re.findall(r'\d+', monitor_config.run_days)) if 1 <= day <= 7})
        if not run_days:
            logger.warning(f"运行日期配置无效: {monitor_config.run_days}，跳过 GuildActivityMonitor")
            return False

        in_run_days = today in run_days
        candidate_days = [day for day in run_days if day != today] if in_run_days else run_days
        delta_days = min((day - today) % 7 for day in candidate_days)
        next_date = now + timedelta(days=delta_days or 7)

        server_update = self.config.guild_activity_monitor.scheduler.server_update
        use_server_time = (server_update.hour, server_update.minute, server_update.second) != (9, 0, 0)
        next_target = datetime.combine(next_date.date(), server_update) if use_server_time else next_date
        status = '在' if in_run_days else '不在'
        action = '本次继续执行' if in_run_days else '跳过 GuildActivityMonitor'
        logger.info(f"今天是周{today}，{status}配置运行日期({monitor_config.run_days})内，"
                    f"{action}，下次运行时间: {next_target}")
        self.set_next_run(task='GuildActivityMonitor', success=None, finish=False, server=False, target=next_target)
        return in_run_days

    def build_keyword_map(self) -> dict:
        """构建活动关键字到任务名的映射"""
        guild_config = self.config.guild_activity_monitor.guild_activity
        keyword_map = {
            '道馆': 'Dokan' if guild_config.Dokan else None,
            '狭间': 'AbyssShadows' if guild_config.AbyssShadows else None,
            '宴会': 'GuildBanquet' if guild_config.GuildBanquet else None,
            '退治': 'DemonRetreat' if guild_config.DemonRetreat else None,
        }
        keyword_map = {k: v for k, v in keyword_map.items() if v}
        logger.info(f"监控活动: {list(keyword_map.keys())}")
        return keyword_map

    def monitor_activities(self, keyword_map: dict):
        """启动活动监控循环"""
        monitor_config = self.config.guild_activity_monitor.guild_activity_monitor_combat_time
        interval = monitor_config.detection_interval
        use_ocr = monitor_config.use_ocr
        keywords = list(keyword_map.keys())

        check_timer = Timer(monitor_config.monitor_duration * 60)
        check_timer.start()
        log_timer = Timer(60)
        log_timer.start()

        if use_ocr:
            previous_ocr_keyword = self.get_notification_info_ocr(keywords)
            logger.info(f"监控启动时屏幕通知: {previous_ocr_keyword or '无'}")
        else:
            previous_records = self.get_notification_info(keywords)
            if previous_records is None:
                logger.warning("读取ADB通知基线失败，将在首次成功读取时建立基线")
            logger.info(
                f"ADB通知基线: 当前游戏通知 {len(previous_records or [])} 条，"
                f"其中匹配监控关键词 {sum(bool(record['keyword']) for record in (previous_records or []))} 条"
            )

        logger.info(f"开始阴阳寮活动监控，持续{monitor_config.monitor_duration}分钟，"
                    f"每{interval}秒检测一次，模式: {'ocr' if use_ocr else 'adb'}")

        stuck_interval = Timer(280)
        while True:
            if not stuck_interval.started() or stuck_interval.reached():
                self.device.stuck_record_clear()
                self.device.stuck_record_add('PAUSE')
                stuck_interval.reset()

            if check_timer.reached():
                logger.info("监控时间到，任务结束")
                raise TaskEnd('GuildActivityMonitor')

            if log_timer.reached():
                remaining = int(check_timer.remain() // 60)
                logger.info(f"监控中... 剩余时间: {remaining}分钟")
                log_timer.reset()

            self.screenshot()

            if use_ocr:
                notification_text = self.get_notification_info_ocr(keywords)
                if notification_text != previous_ocr_keyword:
                    previous_ocr_keyword = notification_text
                    if notification_text:
                        logger.info(f"OCR识别到新活动通知: {notification_text}")
                        self.trigger_activity_task(notification_text, keyword_map[notification_text])
            else:
                current_records = self.get_notification_info(keywords)
                if current_records is not None:
                    if previous_records is None:
                        logger.info(f"ADB通知基线建立完成: {len(current_records)} 条游戏通知")
                    else:
                        previous_signatures = {record['signature'] for record in previous_records}
                        new_records = [record for record in current_records
                                       if record['signature'] not in previous_signatures]
                        for record in new_records:
                            summary = record['summary'] or '（通知内容为空）'
                            if record['keyword']:
                                logger.info(
                                    f"检测到新增/更新的寮活动系统通知: {summary}，"
                                    f"匹配关键词“{record['keyword']}”"
                                )
                                self.trigger_activity_task(record['keyword'], keyword_map[record['keyword']])
                            logger.info(f"检测到新的游戏系统通知，但未匹配已启用活动关键词: {summary}")
                    previous_records = current_records

            time.sleep(interval)

    def trigger_activity_task(self, keyword, task_name):
        """检测到活动关键字后拉起对应任务并结束监控"""
        logger.info(f"检测到关键字 '{keyword}'，启动任务: {task_name}")
        monitor_config = self.config.guild_activity_monitor.guild_activity_monitor_combat_time
        self.set_next_run(task=task_name, success=False, finish=False, server=False, target=datetime.now())
        self.set_next_run(task='GuildActivityMonitor', success=False, finish=False, server=False,
                          target=datetime.now() + timedelta(minutes=monitor_config.recheck_interval))
        raise TaskEnd('GuildActivityMonitor')

    def get_notification_info(self, keywords: list) -> list[dict] | None:
        """通过ADB读取当前游戏通知，并生成可用于识别新增或更新通知的签名。"""
        try:
            output = self.device.adb_shell(['dumpsys', 'notification', '--noredact'])
            records = self._split_notification_records(output)
            game_package = getattr(self.device, 'package', None)
            result = []
            for block in records:
                package_match = re.search(r'\bpkg=([^,\s)]+)', block)
                package_name = package_match.group(1) if package_match else ''
                if game_package and package_name and package_name != game_package:
                    continue

                matched_keyword = next((keyword for keyword in keywords if keyword in block), '')
                summary = self._notification_summary(block)
                key_match = re.search(r'\bkey=([^,\s]+)', block)
                post_time_match = re.search(r'\bpostTime=(\d+)', block)
                normalized_block = re.sub(r'0x[0-9a-fA-F]+', '<addr>', block)
                normalized_block = re.sub(
                    r'\b(when|postTime|rankingTime|updateTime)=\d+',
                    r'\1=<time>', normalized_block
                )
                normalized_block = re.sub(r'\s+', ' ', normalized_block).strip()
                if key_match:
                    signature_source = '|'.join((
                        key_match.group(1),
                        post_time_match.group(1) if post_time_match else '',
                        summary,
                        normalized_block if not post_time_match else '',
                    ))
                else:
                    signature_source = normalized_block
                signature = hashlib.sha1(signature_source.encode('utf-8', errors='replace')).hexdigest()
                result.append({
                    'signature': signature,
                    'keyword': matched_keyword,
                    'summary': summary,
                    'package': package_name,
                })
            return result
        except Exception as e:
            logger.warning(f"获取通知失败: {e}")
            return None

    @staticmethod
    def _split_notification_records(output: str) -> list[str]:
        """优先按Android通知记录拆分，兼容没有NotificationRecord标题的输出。"""
        starts = [match.start() for match in re.finditer(r'NotificationRecord\(', output)]
        if starts:
            return [output[start:end].strip() for start, end in zip(starts, starts[1:] + [len(output)])]

        starts = [match.start() for match in re.finditer(r'\bwhen=\d+', output)]
        if starts:
            return [output[start:end].strip() for start, end in zip(starts, starts[1:] + [len(output)])]
        return []

    @staticmethod
    def _notification_summary(block: str) -> str:
        """仅提取游戏通知的标题和正文用于诊断日志。"""
        fields = []
        for field_name in ('title', 'text', 'bigText', 'subText'):
            match = re.search(rf'android\.{field_name}=([^,\]\n}}]*)', block)
            if match:
                value = match.group(1).strip().strip("'").strip('"')
                if value and value not in fields:
                    fields.append(value)
        if fields:
            return '；'.join(fields)[:240]
        return ''

    def get_notification_info_ocr(self, keywords: list) -> str:
        """通过OCR识别屏幕通知区域，返回活动关键字"""
        for keyword in keywords:
            result = self.O_GUILD_ACTIVITY_NOTIFY.ocr(self.device.image, keyword=keyword)
            if result != (0, 0, 0, 0):
                return keyword
        return ''


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = ScriptTask(c, d)
    t.run()
