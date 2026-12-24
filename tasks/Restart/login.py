# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import random
import numpy as np
from datetime import datetime
from module.base.timer import Timer
from module.config.utils import get_server_next_update, server_time_offset
from module.exception import GameTooManyClickError, GameStuckError, TaskEnd
from module.logger import logger
from tasks.Restart.assets import RestartAssets
from tasks.GameUi.assets import GameUiAssets
from tasks.Component.SwitchAccount.assets import SwitchAccountAssets
from tasks.Component.GeneralBuff.assets import GeneralBuffAssets
from tasks.base_task import BaseTask
import time

# 登录期间 MPay 弹窗「关掉又重弹」的容忍上限，超过说明回车已走不出去，交 Restart 重建
DESKTOP_MPAY_CLOSE_LIMIT = 5
DAILY_RESTART_LIMIT = 5


class LoginHandler(BaseTask, RestartAssets, GameUiAssets, GeneralBuffAssets):
    character: str

    def __init__(self, *wargs, **kwargs):
        super().__init__(*wargs, **kwargs)
        self.character = self.config.restart.login_character_config.character
        self.O_LOGIN_SPECIFIC_SERVE.keyword = self.character
        # self.specific_usr = kwargs['config'].

    @staticmethod
    def _cg_sample(image):
        """采样宽银幕画面，避开右上角按钮和底部字幕。"""
        if image.shape[:2] != (720, 1280):
            return None
        for strip in (image[8:64:4, 80:1040:8], image[656:712:4, 80:1200:8]):
            if np.mean(strip[:, :, :3] < 28) < 0.97:
                return None
        center = image[105:595:8, 96:1184:8, :3].astype(np.int16)
        if center.std() < 6 or np.mean(center > 24) < 0.04:
            return None
        return center

    def _click_login_cg_skip(self):
        if self.appear_then_click(self.I_LOGIN_CG_SKIP):
            logger.info('Login CG: clicked skip by template')
            return True
        if self.ocr_appear_click(self.O_LOGIN_CG_SKIP, exact=True):
            logger.info('Login CG: clicked skip by OCR')
            return True
        return False

    def _app_handle_login(self) -> bool:
        """
        最终是在庭院界面
        :return:
        """
        logger.hr('App login')
        self.device.stuck_record_add('LOGIN_CHECK')

        confirm_timer = Timer(1.5, count=2).start()
        orientation_timer = Timer(10)
        login_success = False
        unknown_since = None
        cg_sample = None
        next_cg_check = 0.0
        # 本次登录已处理过的 MPay 弹窗次数，用于给「关掉又重弹」封顶
        popup_handled = 0

        def handle_desktop_login_popup() -> bool:
            """登录期间处理 MPay 弹窗，返回是否刚关闭了弹窗。

            MPay 是独立顶层窗口，主窗口截图识别不到，只能按 HWND 枚举检查。
            """
            nonlocal popup_handled
            if not self.device.is_desktop or not self.device.find_desktop_login_popup():
                return False
            popup_handled += 1
            if popup_handled > DESKTOP_MPAY_CLOSE_LIMIT:
                raise GameStuckError(
                    f'Desktop MPay login popup reappeared more than {DESKTOP_MPAY_CLOSE_LIMIT} times')
            if not self.device.desktop_confirm_login_popup():
                # 弹窗可能恰好在确认函数最后一次枚举后自行关闭，重新确认避免误判卡死
                if not self.device.find_desktop_login_popup():
                    return True
                # 弹窗仍存活时不能继续识别页面，否则 MPay 会被当成未知页面
                raise GameStuckError('Desktop MPay login popup cannot be closed')
            return True

        while 1:
            # 只有本轮走到未知界面分支才延续计时，已处理的登录弹窗会中断计时。
            previous_unknown, unknown_since = unknown_since, None
            # MPay 可能在启动后、重登时或登录中途反复出现，每轮都要处理
            if handle_desktop_login_popup():
                continue
            # Watch device rotation
            if not login_success and orientation_timer.reached():
                # Screen may rotate after starting an app
                self.device.get_orientation()
                orientation_timer.reset()

            self.device.screenshot()
            # 截图与窗口枚举有竞态，截图后再查一次，避免刚出现的 MPay 进入图像识别
            if handle_desktop_login_popup():
                continue
            # https://github.com/runhey/OnmyojiAutoScript/pull/1761
            if not self.device.check_screen_size_sample():
                continue
            self._burst()

            # 取消继续战斗
            if self.appear_then_click(self.I_UI_CANCEL_SAMLL, interval=0.8):
                logger.info('Cancel continue battle')
                continue
            # 确认进入庭院(优化：先检测加成图标确认在庭院页面，再检测式神录图标)
            if self.appear(self.I_BUFF_1, interval=0.2):
                # 加成图标存在，确认在庭院页面
                if self.appear(self.I_MAIN_GOTO_SHIKIGAMI_RECORDS, interval=0.2):
                    # 式神录图标存在，认为已在庭院
                    if confirm_timer.reached():
                        logger.info('Login to main confirm (buff and shikigami records button appears)')
                        break
                    login_success = True
                else:
                    # 式神录图标不存在，点击展开卷轴
                    if self.click(self.C_LOGIN_SCROLL_CLOSE_AREA, interval=2):
                        logger.info('Click scroll expand area because shikigami records not found')
                        self.screenshot()
                        continue
                    confirm_timer.reset()

            # 网络异常
            # if self.ocr_appear(self.O_LOGIN_NETWORK):
            #     logger.error('Network error')
            #     raise RequestHumanTakeover('Network error')

            # 下载插画
            if self.appear_then_click(self.I_LOGIN_LOAD_DOWN, interval=1):
                logger.info('Download inbetweening')
                continue
            # 不观看视频
            if self.appear_then_click(self.I_UI_CANCEL_SAMLL, interval=0.6):
                logger.info('Close video')
                continue
            # 右上角的红色的关闭
            if self.appear_then_click(self.I_LOGIN_RED_CLOSE, interval=0.6):
                logger.info('Close red close')
                continue
            # 左上角的黄色关闭
            if self.appear_then_click(self.I_LOGIN_YELLOW_CLOSE, interval=0.6):
                logger.info('Close yellow close')
                continue
            # 绑定手机号弹窗
            if self.appear_then_click(self.I_LOGIN_LOGIN_GOTO_BIND_PHONE):
                while 1:
                    self.screenshot()
                    if self.appear_then_click(self.I_UI_CANCEL_SAMLL):
                        logger.info("Close bind phone")
                        break
                continue
            # 关闭各种邀请弹窗(主要时结界卡寄养邀请)
            from tasks.Component.GeneralInvite.assets import GeneralInviteAssets as gia
            if self.appear_then_click(gia.I_I_REJECT, interval=0.8):
                logger.info("reject invites")
                continue
            # 关闭阴阳师精灵提示
            if self.appear_then_click(self.I_LOGIN_LOGIN_ONMYOJI_GENIE):
                logger.info("click onmyoji genie")
                continue
            # mumu模拟器的全新引擎版本
            if self.appear_then_click(self.I_UPDATE_BACKGROUND, interval=2):
                continue
            # 点击屏幕进入游戏
            if self.appear(self.I_LOGIN_SPECIFIC_SERVE, interval=0.6) \
                    and self.ocr_appear_click(self.O_LOGIN_SPECIFIC_SERVE, interval=0.6):
                while True:
                    self.screenshot()
                    if self.appear(self.I_LOGIN_SPECIFIC_SERVE):
                        self.click(self.C_LOGIN_ENSURE_LOGIN_CHARACTER_IN_SAME_SVR, interval=2)
                        continue
                    break
                logger.info('login specific user')
                continue
            
            # 创建角色, 误入新区直接重启
            if self.appear(self.I_CREATE_ACCOUNT):
                logger.warning('Appear create account')
                raise GameStuckError('Appear create account')

            # Handle server selection before checking the rating badge because the new-server icon can shift it.
            if self.appear(self.I_CHARACTARS, interval=1):
                logger.info('误入区服设置')
                # https://github.com/runhey/OnmyojiAutoScript/issues/585
                self.device.click(x=106, y=535)
                continue
                
            # Accept the 16+ age-rating badge used by the current login screen.
            if not self.appear(self.I_LOGIN_16):
                if login_success or self.appear(self.I_BUFF_1) or self.appear(self.I_LOGIN_SPECIFIC_SERVE):
                    continue
                now = time.monotonic()
                if previous_unknown is None:
                    cg_sample = None
                    previous_unknown = now
                unknown_since = previous_unknown
                if now - unknown_since < 5 or now < next_cg_check:
                    continue
                # 按钮已显示时直接识别，兼容没有上下黑边的 CG。
                if self._click_login_cg_skip():
                    next_cg_check = time.monotonic() + 3
                    unknown_since = None
                    continue
                sample = self._cg_sample(self.device.image)
                moving = (sample is not None and cg_sample is not None
                          and np.mean(np.abs(sample - cg_sample) > 12) > 0.03)
                cg_sample = sample
                if not moving:
                    next_cg_check = time.monotonic() + 1
                    continue
                logger.info('Login CG: moving letterboxed image, reveal controls')
                self.device.click(x=640, y=360)
                cg_sample = None
                time.sleep(0.5)
                self.device.screenshot()
                if self.device.check_screen_size_sample():
                    self._click_login_cg_skip()
                next_cg_check = time.monotonic() + 3
                continue
            
            # 登录体验服时，点击“进入游戏”速度过快，可能会出现体验服的弹窗
            if self.appear(self.I_EARLY_SERVER):
                if self.appear_then_click(self.I_EARLY_SERVER_CANCEL):
                    logger.info('Cancel switch from early server to normal server')
                    continue
            if self.ocr_appear_click(self.O_LOGIN_ENTER_GAME_ORIGIN, interval=3) or self.ocr_appear_click(self.O_LOGIN_ENTER_GAME, interval=3):
                self.wait_until_appear(self.I_LOGIN_SPECIFIC_SERVE, True, wait_time=5)
                continue

        return login_success

    def _daily_restart_count(self) -> tuple[str, int]:
        server_day = (datetime.now() + server_time_offset()).date().isoformat()
        state = self.config.model.daily_restart_state
        if not isinstance(state, dict) or state.get('date') != server_day:
            state = {'date': server_day, 'count': 0}
            self.config.model.daily_restart_state = state
        try:
            count = max(0, int(state.get('count', 0)))
        except (TypeError, ValueError):
            count = 0
        return server_day, count

    def _record_daily_restart(self) -> tuple[str, int]:
        server_day, count = self._daily_restart_count()
        if count >= DAILY_RESTART_LIMIT:
            self._defer_restart_until_tomorrow(server_day)
        count += 1
        self.config.model.daily_restart_state = {
            'date': server_day,
            'count': count,
        }
        return server_day, count

    def _defer_restart_until_tomorrow(self, server_day: str) -> None:
        next_retry = get_server_next_update('00:05')
        self.set_next_run(task='Restart', target=next_retry, server=False)
        logger.critical(
            f'服务器日期 {server_day} 的游戏启动/重启次数已达上限 '
            f'{DAILY_RESTART_LIMIT} 次，停止重启，下一次在 {next_retry:%Y-%m-%d %H:%M:%S} 重试'
        )
        raise TaskEnd('Daily restart limit reached')

    def app_handle_login(self) -> bool:
        retry_count = 0
        while True:
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            try:
                self._app_handle_login()
                # 桌面：登录成功后标记登录态，app_is_running 才会判定为已在游戏中
                if self.device.is_desktop:
                    self.device.desktop_mark_logged_in()
            except (GameTooManyClickError, GameStuckError) as e:
                logger.warning(f'Login failed: {e}')
            else:
                if not self.config.restart.harvest_config.enable:
                    return True
                try:
                    self.harvest()
                    return True
                except (GameTooManyClickError, GameStuckError) as e:
                    logger.warning(f'Harvest interrupted after login: {e}')
                try:
                    if self._recover_harvest():
                        logger.info('Courtyard recovered, skip remaining harvest')
                        return True
                except (GameTooManyClickError, GameStuckError) as e:
                    logger.warning(f'Harvest recovery interrupted: {e}')
                logger.warning('Cannot recover courtyard after harvest')
            retry_count += 1
            _, daily_restart_count = self._record_daily_restart()
            logger.warning(
                f'Restarting game after failed login/harvest attempt {retry_count}; '
                f'daily restart {daily_restart_count}/{DAILY_RESTART_LIMIT}'
            )
            self.device.app_stop()
            self.device.app_start()

    def _recover_harvest(self) -> bool:
        # Re-identify the screen without repeating the failed yellow back button.
        self.device.stuck_record_clear()
        deadline = time.monotonic() + 15
        next_action = time.monotonic() + 1
        back_sent = False
        while time.monotonic() < deadline:
            self.screenshot()
            if time.monotonic() < next_action:
                continue
            if self.appear(self.I_BUFF_1):
                if self.appear(self.I_MAIN_GOTO_SHIKIGAMI_RECORDS):
                    return True
                self.click(self.C_LOGIN_SCROLL_CLOSE_AREA, interval=2)
            elif (self.ui_reward_appear_click()
                  or self.appear_then_click(self.I_UI_AWARD, interval=1)
                  or self.appear_then_click(self.I_LOGIN_RED_CLOSE, interval=1)
                  or self.appear_then_click(self.I_UI_BACK_GRAY, interval=2)):
                pass
            elif not back_sent and not self.device.is_desktop and self.appear(self.I_PAGE):
                self.device.adb_shell(['input', 'keyevent', '4'])
                back_sent = True
            next_action = time.monotonic() + 1
        return False

    def harvest(self):
        """
        获得奖励
        :return: 如果没有发现任何奖励后退出
        """
        logger.hr('Harvest')
        harvest = self.config.restart.harvest_config
        timer_harvest = Timer(5)  # 如果连续5秒没有发现任何奖励，退出
        yellow_clicks = 0
        yellow_clicked_at = None
        yellow_frame = None
        yellow_stable_since = 0.0
        yellow_missing_since = None
        skip_default = False
        courtyard_affairs_done = False  # 庭院事务只执行一次
        while 1:
            self.device.screenshot()
            # https://github.com/runhey/OnmyojiAutoScript/pull/1761
            if not self.device.check_screen_size_sample():
                continue
            self._burst()

            # 获得插画：全屏弹窗，没有关闭控件。弹窗会遮挡后续所有识别，
            if self.appear(self.I_UI_SHARE, interval=0.5):
                logger.info('Close illustration popup')
                if self.device.is_desktop:
                    self.device.click(x=80, y=60)
                else:
                    self.device.adb_shell(['input', 'keyevent', '4'])
                timer_harvest.reset()
                continue

            # 点击'获得奖励'
            if self.ui_reward_appear_click():
                timer_harvest.reset()
                continue
            # 获得奖励
            if self.appear_then_click(self.I_UI_AWARD, interval=0.2):
                timer_harvest.reset()
                continue
            # 偶尔会打开到聊天频道
            if self.appear_then_click(self.I_HARVEST_CHAT_CLOSE, interval=1):
                timer_harvest.reset()
                continue
            # 偶尔会进入其他页面
            # 加载时返回按钮可能持续显示或短暂消失。弹窗仍由上面的逻辑处理。
            now = time.monotonic()
            if self.appear(self.I_LOGIN_YELLOW_CLOSE):
                yellow_missing_since = None
                if yellow_clicked_at is not None:
                    elapsed = now - yellow_clicked_at
                    frame = self.device.image[120:690:8, 180:1210:8, :3].astype(np.int16)
                    if yellow_frame is None or np.mean(np.abs(frame - yellow_frame) > 12) > 0.03:
                        yellow_frame = frame
                        yellow_stable_since = now
                    # 页面仍在变化时延长等待，避免动画导致无限等待。
                    if elapsed < 6 or (elapsed < 12 and now - yellow_stable_since < 1):
                        continue
                if yellow_clicks >= 3:
                    raise GameStuckError('Yellow back button still visible after 3 attempts and loading waits')
                self.click(self.I_LOGIN_YELLOW_CLOSE)
                yellow_clicks += 1
                yellow_clicked_at = time.monotonic()
                yellow_frame = None
                timer_harvest.reset()
                logger.info(f'Harvest: clicked yellow back {yellow_clicks}/3, waiting for page transition')
                continue
            if yellow_clicked_at is not None:
                if yellow_missing_since is None:
                    yellow_missing_since = now
                if now - yellow_missing_since < 0.8 and not self.appear(self.I_BUFF_1):
                    continue
                yellow_clicks = 0
                yellow_clicked_at = None
                yellow_missing_since = None
                timer_harvest.reset()
            # 关闭宠物小屋
            if self.appear_then_click(self.I_HARVEST_BACK_PET_HOUSE, interval=0.6):
                timer_harvest.reset()
                logger.info('Close yellow close')
                continue
            # 御魂溢确认
            if self.appear_then_click(self.I_UI_CONFIRM_SAMLL, interval=2.5):
                timer_harvest.reset()
                skip_default = True
                logger.info('Soul overflow')
                continue
            # 关闭姿度出现的蒙版
            if self.appear(self.I_HARVEST_ZIDU, interval=1):
                timer_harvest.reset()
                self.I_HARVEST_ZIDU.roi_front[0] -= 200
                self.I_HARVEST_ZIDU.roi_front[1] -= 200
                if self.click(self.I_HARVEST_ZIDU, interval=2):
                    logger.info('Close zidu')
                continue

            # 庭院事务
            if harvest.enable_courtyard_affairs and not courtyard_affairs_done:
                self.harvest_courtyard_affairs()
                timer_harvest.reset()
                courtyard_affairs_done = True
                continue
            # 勾玉
            if harvest.enable_jade and self.appear_then_click(self.I_HARVEST_JADE, interval=1.5):
                timer_harvest.reset()
                continue
            # 签到
            if harvest.enable_sign and self.appear_then_click(self.I_HARVEST_SIGN, interval=1.5):
                self.wait_until_appear(self.I_HARVEST_SIGN_2, wait_time=2)
                timer_harvest.reset()
                continue
            # 某些活动的特殊签到，有空看到就删掉
            if harvest.enable_sign and self.appear_then_click(self.I_HARVEST_SIGN_3, interval=0.7):
                timer_harvest.reset()
                continue
            if harvest.enable_sign and self.appear_then_click(self.I_HARVEST_SIGN_4, interval=1):
                timer_harvest.reset()
                continue
            if harvest.enable_sign and self.appear_then_click(self.I_HARVEST_SIGN_2, interval=1.5):
                self.wait_until_appear(self.I_LOGIN_RED_CLOSE, wait_time=2)
                timer_harvest.reset()
                continue
            # 999天的签到福袋
            if harvest.enable_sign_999 and self.appear_then_click(self.I_HARVEST_SIGN_999, interval=1.5):
                timer_harvest.reset()
                continue
            # 判断是否勾选了收取邮件（不收取邮件可以查看每日收获）
            if not skip_default and harvest.enable_mail and self.harvest_mail():
                timer_harvest.reset()
                continue
            if harvest.enable_ap and self.appear_then_click(self.I_HARVEST_AP, interval=1, threshold=0.7):
                timer_harvest.reset()
                continue
            # 御魂觉醒加成
            if harvest.enable_soul and self.appear_then_click(self.I_HARVEST_SOUL, interval=1):
                timer_harvest.reset()
                continue
            # 寮包
            if harvest.enable_guild_reward and self.appear_then_click(self.I_HARVEST_GUILD_REWARD, interval=2):
                timer_harvest.reset()
                continue
            # 自选御魂
            if harvest.enable_six_star and not skip_default and self.appear(self.I_HARVEST_SOUL_1):
                logger.info('Select soul 2')
                self.ui_click(self.I_HARVEST_SOUL_1, stop=self.I_HARVEST_SOUL_2)
                self.ui_click(self.I_HARVEST_SOUL_2, stop=self.I_HARVEST_SOUL_3, interval=3)
                self.ui_click_until_disappear(click=self.I_HARVEST_SOUL_3)
                timer_harvest.reset()

            # 红色的关闭
            if self.appear(self.I_LOGIN_RED_CLOSE):
                self.click(self.I_LOGIN_RED_CLOSE, interval=2)
                timer_harvest.reset()
                continue
            # 误点击到用户中心
            if self.appear_then_click(self.I_UI_BACK_GRAY, interval=2):
                timer_harvest.reset()
                continue

            # 五秒内没有发现任何奖励，退出
            if not timer_harvest.started():
                timer_harvest.start()
            else:
                if timer_harvest.reached():
                    logger.info('No more reward')
                    return

    def set_specific_usr(self, character: str):
        self.character = character
        self.O_LOGIN_SPECIFIC_SERVE.keyword = character

    def harvest_mail(self) -> bool:
        if not self.appear_multi_scale(self.I_HARVEST_MAIL,scale_range=(0.8, 1.1)) and \
                not self.appear(self.I_HARVEST_MAIL_COPY):
            if not self.appear(self.I_READ_ALL_MAIL):
                return False
        # https://github.com/nearaura/OnmyojiAutoScript/issues/61
        if self.appear(SwitchAccountAssets.I_SA_USER_CENTER_PROFILE) or \
                self.appear(SwitchAccountAssets.I_SA_SWITCH_ACCOUNT_BTN):
            return False
        logger.info('Harvest mail')
        open_mail_timer = Timer(15).start()
        while 1:
            self.screenshot()
            if self.appear(self.I_READ_ALL_MAIL):
                break
            if open_mail_timer.reached():
                logger.warning('Harvest mail page did not open within 15 seconds, skip mail harvest')
                return False
            if self.appear_then_click_multi_scale(self.I_HARVEST_MAIL, interval=1.5, scale_range=(0.8, 1.1)):
                continue
            if self.appear_then_click(self.I_HARVEST_MAIL_COPY, interval=1.5):
                continue
        timeout_timer = Timer(6).start()
        logger.info('Exec harvest mail')
        while 1:
            self.screenshot()
            if timeout_timer.reached():
                break
            if self.appear_then_click(self.I_UI_CONFIRM, interval=0.8):
                break

            if self.appear_then_click(self.I_READ_ALL_MAIL, interval=1.5):
                continue
            if self.appear_then_click(self.I_HARVEST_MAIL_ALL, interval=1.5):
                continue
            if self.appear_then_click(self.I_MAIL_RED_POINT, interval=4):
                continue
        self.ui_click_until_disappear(self.I_LOGIN_RED_CLOSE)
        return True
    
    def harvest_courtyard_affairs(self) -> bool:
        if not self.ui_click_multi_scale(self.I_NOTE, self.I_PAGE, timeout=3, scale_range=(0.8, 1.2)):
            logger.warning('courtyard affairs timeout!')
            return False
        count_success = 0
        daily_clicked = False
        daily_ready_at = 0.0
        clicked_at = None
        stable_frame = None
        stable_since = 0.0
        deadline = time.monotonic() + 60
        while True:
            self.screenshot()
            if time.monotonic() >= deadline:
                raise GameStuckError('Courtyard affairs timed out')
            # A popup or a missing button interrupts the stability check.
            previous_frame, stable_frame = stable_frame, None
            # 庭院一键完成也可能弹出六星御魂选择框。
            if self.config.restart.harvest_config.enable_six_star:
                if (self.appear_then_click(self.I_HARVEST_SOUL_2, interval=1)
                        or self.appear_then_click(self.I_HARVEST_SOUL_3, interval=1)):
                    continue
            elif self.appear(self.I_HARVEST_SOUL_2) or self.appear(self.I_HARVEST_SOUL_3):
                logger.info('Skip six-star soul selection')
                return False
            # 点击'获得奖励'
            if self.ui_reward_appear_click():
                continue
            # 获得奖励
            if self.appear_then_click(self.I_UI_AWARD, interval=0.2):
                continue
            # 式神满级，是否提取物经验？确定
            if self.appear_then_click(self.I_CONFIRM, interval=1):
                continue

            if self.appear_then_click(self.I_SUCCESS_CLAIMED, interval=1):
                continue
            if self.appear_then_click(self.I_SKIP):# 万花牌跳过
                continue
            if self.appear_then_click(self.I_LOGIN_RED_CLOSE, interval=1):# 万花牌X
                continue
            now = time.monotonic()
            if now < daily_ready_at:
                continue
            if self.appear(self.I_NO_TASKS):
                logger.info('Courtyard affairs completed')
                break
            if not daily_clicked and self.appear_then_click(self.I_DAILY):
                daily_clicked = True
                daily_ready_at = time.monotonic() + 1
                continue

            if clicked_at is not None and now - clicked_at >= 5:
                logger.info('Courtyard refresh timed out, recheck page')
                clicked_at = None
                if count_success >= 3:
                    break
                continue
            if not self.appear(self.I_COMPLETE_TASKS):
                continue
            if count_success:
                # Sample the task panel and button, excluding animated screen edges.
                frame = self.device.image[120:690:8, 180:1210:8, :3].astype(np.int16)
                if previous_frame is None or np.mean(np.abs(frame - previous_frame) > 12) > 0.03:
                    stable_frame = frame
                    stable_since = now
                    continue
                stable_frame = previous_frame
                if now - stable_since < 0.4 or (clicked_at is not None and now - clicked_at < 0.8):
                    continue
            if count_success >= 3:
                logger.info('Courtyard complete button still visible after 3 clicks')
                break
            self.click(self.I_COMPLETE_TASKS)
            self._courtyard_complete_clicked = True
            daily_clicked = True
            clicked_at = time.monotonic()
            stable_frame = None
            count_success += 1
        return True
