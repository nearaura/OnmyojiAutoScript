# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
from datetime import datetime, time

from module.base.timer import Timer
from tasks.Restart.config_scheduler import Scheduler
from tasks.Restart.login import LoginHandler, DAILY_RESTART_LIMIT
from tasks.Restart.assets import RestartAssets
from tasks.base_task import BaseTask, Time

from module.logger import logger
from module.exception import (TaskEnd,
                              RequestHumanTakeover,
                              GameNotRunningError,
                              GameStuckError,
                              GameTooManyClickError)

# 桌面客户端「启动+登录」的就地重试轮数：Restart 就是负责启动客户端的任务，
# 起不来必须自己扛住，抛给调度器会形成无限重启循环
DESKTOP_RESTART_ATTEMPTS = 3


class ScriptTask(LoginHandler):

    def run(self) -> None:
        """
        主要就是登录的模块
        :return:
        """
        if not self.delay_pending_tasks():
            self.app_restart()
        raise TaskEnd('ScriptTask end')

    def app_stop(self):
        logger.hr('App stop')
        self.device.app_stop()

    def app_start(self):
        logger.hr('App start')
        if self.device.is_desktop:
            self._desktop_start_and_login()
            return
        self.device.app_start()
        self.app_handle_login()
        # self.ensure_no_unfinished_campaign()

    def app_restart(self):
        logger.hr('App restart')
        _, daily_restart_count = self._record_daily_restart()
        logger.info(
            f'今日游戏启动/重启次数 {daily_restart_count}/{DAILY_RESTART_LIMIT}'
        )
        self._courtyard_complete_clicked = False
        if self.device.is_desktop:
            if self.config.script.desktop.restart_when_window_exists:
                self._desktop_restart_and_login()
            else:
                # 客户端可能刚被自动拉起并停在登录页，此时直接复用；已登录时才真正重启
                if self.device.app_is_running():
                    self.device.app_stop()
                self._desktop_start_and_login()
        else:
            self.device.app_stop()
            self.device.app_start()
            self.app_handle_login()

        # 仅在 Restart 登录成功后执行，避免切换账号、导航登录和登录重试重复挑战。
        harvest = self.config.restart.harvest_config
        today = datetime.now().date().isoformat()
        if harvest.enable and harvest.enable_orochi_ten and self._courtyard_complete_clicked:
            if harvest.orochi_ten_last_run_date == today:
                logger.info(f'Harvest: Orochi 10 already completed today ({today}), skip')
            else:
                self._harvest_orochi_ten()

        self.set_next_run(task='Restart', success=True, finish=True, server=True)
        # 如果启用了定时领体力（每天 12-14、20-22 时内各有 20 体力）
        if harvest.enable and harvest.enable_ap:
            now = datetime.now()
            # 如果时间在00:00-12:00之间则设定时间为当日 12 时
            if now.time() < time(12, 0):
                self.custom_next_run(task='Restart', custom_time=Time(12, 0), time_delta=0)
            # 如果时间在12:00-20:00之间则设定时间为当日 20 时
            elif now.time() >= time(12, 0) and now.time() < time(20, 0):
                self.custom_next_run(task='Restart', custom_time=Time(20, 0), time_delta=0)
            # 如果时间在20:00-23:59之间则设定时间为次日 12 时
            else:
                self.custom_next_run(task='Restart', custom_time=Time(12, 0), time_delta=1)

    def _harvest_orochi_ten(self) -> None:
        # 不调用御魂任务的 run()，避免循环刷取或改写御魂任务下次运行时间。
        from tasks.GameUi.page import page_main
        from tasks.Orochi.config import Layer
        from tasks.Orochi.page import page_orochi
        from tasks.Orochi.script_task import ScriptTask as OrochiTask
        from tasks.GameUi.page import page_shikigami_records

        logger.hr('Harvest Orochi 10')
        battle = OrochiTask(config=self.config, device=self.device)
        completed = False
        # 收菜后庭院主标记可能缺失，用卷轴入口和探索灯笼交叉确认。
        courtyard = Timer(3).start()
        while not courtyard.reached():
            battle.screenshot()
            if battle.appear(battle.I_CHECK_MAIN) or battle.appear(battle.I_CHECK_EXPLORATION):
                break
            if (battle.appear(battle.I_MAIN_GOTO_SHIKIGAMI_RECORDS)
                    and battle.appear_then_click(battle.I_MAIN_GOTO_EXPLORATION)):
                logger.info('Harvest: courtyard confirmed by scroll and exploration lantern')
                battle.wait_until_appear(battle.I_CHECK_EXPLORATION, wait_time=8)
                break
        battle.goto_page(page_orochi, skip_first_screenshot=False)
        try:
            if not battle.check_layer(Layer.TEN):
                logger.warning('Harvest: Orochi 10 not found, skip challenge')
                return
            harvest = self.config.restart.harvest_config
            if harvest.orochi_ten_switch_soul_enable:
                logger.info('Switch soul preset before harvest Orochi 10')
                battle.goto_page(page_shikigami_records, skip_first_screenshot=False)
                battle.run_switch_soul(harvest.orochi_ten_switch_group_team)
                battle.goto_page(page_orochi, skip_first_screenshot=False)
                if not battle.check_layer(Layer.TEN):
                    logger.warning('Harvest: Orochi 10 not found after switching soul')
                    return
            config = self.config.orochi.general_battle_config
            battle.check_lock(config.lock_team_enable)
            if not battle.wait_until_appear(battle.I_OROCHI_FIRE, wait_time=5):
                logger.warning('Harvest: challenge button not found, skip Orochi 10')
                return
            battle.click(battle.I_OROCHI_FIRE)
            # 只点击一次。体力不足或点击未生效时，不进入无限战斗等待。
            entry = Timer(15).start()
            while not entry.reached():
                battle.screenshot()
                if (battle.is_in_prepare(False) or battle.is_in_real_battle(False)
                        or battle.appear(battle.I_DISABLE_7DAYS_DIFF_SOUL)
                        or battle.appear(battle.I_CONFIRM_CLOSE_DIFF_SOUL)):
                    break
            else:
                logger.warning('Harvest: Orochi 10 did not start within 15s, skip')
                return
            won = battle.run_general_battle(config=config)
            completed = True
            logger.info(f'Harvest Orochi 10 finished, win={won}')
            # 御魂胜利结算后可能出现小小宠物的宝藏弹窗。
            # 弹窗可能晚于战斗结算出现，先限时等待它稳定显示，避免首帧没出现就直接导航。
            if battle.wait_until_appear(battle.I_PET_PRESENT, wait_time=8):
                logger.info('Harvest: pet treasure popup detected')
                pet_popup_timer = Timer(12).start()
                pet_popup_clicks = 0
                while not pet_popup_timer.reached():
                    battle.screenshot()
                    if not battle.appear(battle.I_PET_PRESENT):
                        logger.info('Harvest: pet treasure popup closed')
                        break
                    if pet_popup_clicks >= 8:
                        logger.warning('Harvest: pet treasure popup did not close after 8 clicks')
                        break
                    if battle.click(battle.C_WIN_3, interval=0.8):
                        pet_popup_clicks += 1
                        logger.info(f'Harvest: dismiss pet treasure popup {pet_popup_clicks}/8')
            else:
                logger.info('Harvest: no pet treasure popup appeared, continue to courtyard')
        finally:
            battle.goto_page(page_main, skip_first_screenshot=False)
        if completed:
            finished_date = datetime.now().date().isoformat()
            self.config.model.restart.harvest_config.orochi_ten_last_run_date = finished_date
            self.config.save()
            logger.info(f'Harvest: recorded Orochi 10 completion date {finished_date}')

    def _desktop_start_and_login(self) -> None:
        """桌面模式：拉起客户端并登录，客户端窗口丢失时就地重拉，不把异常抛给调度器。

        Restart 就是负责启动客户端的任务：GameNotRunningError 抛出去会被 script.py
        接住再 task_call('Restart')，形成无限重启循环（每轮日志都「正常」，比直接崩
        更难排查），所以必须在这里就地消化。登录流程自身的失败重试由 app_handle_login
        内部完成（它会关掉客户端再重拉），这里只补「客户端窗口丢失」这一类重拉。
        """
        for attempt in range(1, DESKTOP_RESTART_ATTEMPTS + 1):
            try:
                self.device.app_start()
                self.app_handle_login()
                return
            except (GameNotRunningError, GameStuckError, GameTooManyClickError) as e:
                logger.warning(f'桌面客户端启动后仍未就绪（第 {attempt}/{DESKTOP_RESTART_ATTEMPTS} 轮）: {e}')
                # 每轮失败都清掉本轮客户端，否则残留窗口会干扰下一轮的新窗口识别
                logger.info('清理本轮残留客户端')
                if not self.device.desktop_stop_client():
                    # 关不掉就别重建：残留窗口会让下一轮绑错句柄，越试越乱
                    logger.critical('桌面客户端无法关闭，残留进程会干扰重建，请手动结束该进程')
                    raise RequestHumanTakeover
        logger.critical(f'桌面客户端连续 {DESKTOP_RESTART_ATTEMPTS} 轮启动失败，请检查客户端与机器状态')
        raise RequestHumanTakeover

    def _desktop_restart_and_login(self) -> None:
        """桌面模式：既有窗口就强杀重拉（真正的重启），不存在则只确保启动。

        刚拉起的实例（网易 logo 先出、窗口标题后出，ensure_launched 在标题一出现就绑定）
        不该再杀一次，否则会唤起两次客户端 —— 由 desktop_window_is_own_launch 区分。
        """
        if self.device.desktop_window_exists():
            if self.device.desktop_window_is_own_launch():
                logger.info('桌面客户端窗口存在，但这是本轮刚拉起的实例，跳过强制重启')
            else:
                logger.info('桌面客户端窗口存在，执行强制重启')
                if not self.device.desktop_stop_client():
                    logger.error('桌面客户端窗口存在但无法关闭，拒绝重建以免多开')
                    raise RequestHumanTakeover(
                        '桌面客户端窗口存在但无法关闭，请手动结束该进程后重试')
        self._desktop_start_and_login()

    def delay_pending_tasks(self) -> bool:
        """
        周三更新游戏的时候延迟
        @return:
        """
        datetime_now = datetime.now()
        if not (datetime_now.weekday() == 2 and 6 <= datetime_now.hour <= 8):
            return False
        logger.info("The game server is updating, delay the pending tasks to 9:00")
        logger.warning('Delay pending tasks')
        # running 中的必然是 Restart
        for task in self.config.pending_task:
            print(task.command)
            self.set_next_run(task=task.command, target=datetime_now.replace(hour=9, minute=0, second=0, microsecond=0))
        self.set_next_run(task='Restart', success=True, finish=True, server=True)
        return True


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    config = Config('oas1')
    device = Device(config)
    task = ScriptTask(config, device)
    for i in range(3):
        task.app_restart()
    # task.config.update_scheduler()
    # task.delay_pending_tasks()









