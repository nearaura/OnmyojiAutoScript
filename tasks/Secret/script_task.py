# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import re
import time
from cached_property import cached_property
from datetime import datetime, timedelta

from module.exception import GamePageUnknownError, TaskEnd
from module.logger import logger
from module.base.timer import Timer
from module.atom.ocr import RuleOcr

from tasks.GameUi.game_ui import GameUi
from tasks.GameUi.page import page_main, page_secret_zones, page_shikigami_records
from tasks.Secret.config import SecretConfig, Secret
from tasks.Secret.assets import SecretAssets
from tasks.Component.GeneralBattle.general_battle import GeneralBattle
from tasks.Component.GeneralBattle.config_general_battle import GeneralBattleConfig
from tasks.Component.SwitchSoul.switch_soul import SwitchSoul
from tasks.Component.GeneralBuff.config_buff import BuffClass
from tasks.WeeklyTrifles.assets import WeeklyTriflesAssets


class ScriptTask(GameUi, GeneralBattle, SwitchSoul, SecretAssets):
    lay_list = ['壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖', '拾']

    @cached_property
    def match_layer(self) -> dict:
        return {
            '壹': 1, '贰': 2,
            '叁': 3, '肆': 4,
            '伍': 5, '陆': 6,
            '柒': 7, '捌': 8,
            '玖': 9, '拾': 10,
        }

    @cached_property
    def battle_config(self) -> GeneralBattleConfig:
        conf = self.config.model.secret.general_battle
        conf.lock_team_enable = False
        return conf

    def run(self):
        self.check_time()
        secret: Secret = self.config.secret
        con = secret.secret_config
        if secret.switch_soul.enable:
            self.goto_page(page_shikigami_records)
            self.run_switch_soul(secret.switch_soul.switch_group_team)
        if secret.switch_soul.enable_switch_by_name:
            self.goto_page(page_shikigami_records)
            self.run_switch_soul_by_name(secret.switch_soul.group_name, secret.switch_soul.team_name)
        completed = False
        try:
            self.goto_page(page_secret_zones)
            completed = self._challenge_layers(con)
            self.ui_click(self.I_UI_BACK_BLUE, self.I_UI_BACK_YELLOW, timeout=8)
            self.goto_page(page_main, skip_first_screenshot=False)
            if con.secret_gold_50 or con.secret_gold_100:
                self.open_buff()
                if con.secret_gold_50:
                    self.gold_50(False)
                if con.secret_gold_100:
                    self.gold_100(False)
                self.close_buff()
        except GamePageUnknownError:
            logger.warning('Secret: page navigation failed')
            raise
        finally:
            if completed:
                self._schedule_monday(datetime.now())
            else:
                self.set_next_run(task='Secret', success=False, finish=True)
        raise TaskEnd('Secret')

    def _challenge_layers(self, con: SecretConfig) -> bool:
        max_layer = 8 if not con.layer_9 else (10 if con.layer_10 else 9)
        logger.info(f'Secret: target layer {max_layer}')
        if not self.ui_click(self.I_SE_ENTER, self.I_SE_FIRE, timeout=15):
            logger.warning('Secret: entry timed out')
            return False
        if not self.wait_until_appear(self.I_SE_PLACEMENT, wait_time=5):
            logger.warning('Secret: ranking icon not found after entry')
            return False

        first_battle = True
        scan_timer = Timer(30).start()
        while not scan_timer.reached():
            self.screenshot()
            if self.appear(self.I_SE_FINISHED_1):
                logger.info('Secret zone finished')
                return True
            if not self.appear(self.I_SE_FIRE):
                continue
            layer = self.find_battle()
            if not layer:
                if self.appear(WeeklyTriflesAssets.I_WT_SE_SHARE):
                    logger.info('Secret: completion share button found')
                    return True
                text = self.O_SE_TOTAL_TIME.ocr_single(self.device.image)
                if text and '尚未' not in text and re.search(r'\d+\s*(?:[：:]\s*\d+|分|秒)', text):
                    logger.info(f'Secret: recorded completion time {text}')
                    return True
                continue
            logger.info(f'Current layer: {layer}')
            if layer > max_layer:
                logger.info('Secret: configured layers already cleared')
                return True

            buff = []
            if first_battle and layer <= 5:
                if con.secret_gold_50:
                    buff.append(BuffClass.GOLD_50)
                if con.secret_gold_100:
                    buff.append(BuffClass.GOLD_100)
            elif layer == 6:
                if con.secret_gold_50:
                    buff.append(BuffClass.GOLD_50_CLOSE)
                if con.secret_gold_100:
                    buff.append(BuffClass.GOLD_100_CLOSE)
            first_battle = False
            if not self.click_battle():
                logger.warning(f'Secret: challenge did not start on layer {layer}')
                return False
            if not self.run_general_battle(self.battle_config, buff=buff or None):
                logger.warning(f'Secret: battle failed on layer {layer}')
                return False
            if layer == max_layer:
                logger.info(f'Secret: cleared target layer {layer}')
                return True
            scan_timer.reset()

        logger.warning('Secret: could not confirm next layer or completion within 30s')
        return False

    def find_battle(self, screenshot: bool = False) -> int or None:
        """
        自动寻找挑战的层数并且选定 , 找不到会向下划一点
        :return: 如果找得到返回层数，找不到返回None
        """

        def set_layer_roi(ocr_target: RuleOcr, roi: tuple):
            ocr_target.roi[0] = int(roi[0]) - 225
            ocr_target.roi[1] = int(roi[1]) - 40

        def check_layer(ocr_target: RuleOcr, roi=None) -> int or None:
            #
            # 手动留了一个bug： 即使匹配到了未通关 但是在判断层数的时候还是会先判断第一个是什么的
            level = ocr_target.ocr(self.device.image)
            if not isinstance(level, str):
                logger.warning(f'OCR failed, try again {level}')
            level = level.replace('·', '').replace(' ', '').replace('。', '').replace('武', '贰')
            if level not in self.lay_list and roi:
                print(roi)
                print(ocr_target.roi)
                set_layer_roi(ocr_target, roi)
                self.screenshot()
                level = ocr_target.ocr(self.device.image)
            if level not in self.lay_list:
                return None
            try:
                return self.match_layer[level]
            except KeyError:
                logger.warning(f'OCR failed, try again {level}')
                return None

        def confirm_layer(ocr_target: RuleOcr, roi=None) -> int or None:
            """
            检查层数， 启用函数check_layer
            :param ocr_target:
            :param roi:
            :return:
            """
            ocr_target.roi[0] = int(roi[0]) - 118
            ocr_target.roi[1] = int(roi[1]) + 37
            # print(f'检测到的未通过ROI: {roi}')
            # print(f'检测到的勾玉数量ROI: {ocr_target.roi}')
            jade_num = ocr_target.ocr(self.device.image)
            if isinstance(jade_num, str):
                logger.warning(f'OCR failed, try again {jade_num}')
                return None
            elif not isinstance(jade_num, int):
                logger.warning(f'OCR failed, try again {jade_num}')
                return None
            if jade_num < 7:
                # 第一个的时候可能是没有检测到
                gold_number = self.O_SE_GOLD.ocr(self.device.image)
                if isinstance(gold_number, int) and (gold_number == 10000 or gold_number == 18000):
                    logger.info(f'No find jade number, but find gold number {gold_number}')
                    return 1
                return None
            elif jade_num > 70:
                logger.warning(f'OCR failed, try again {jade_num}')
                return None
            # 勾玉数量 = 层数 * 7
            try:
                lr = jade_num // 7
                return lr
            except TypeError:
                logger.warning(f'OCR failed, try again {jade_num}')
                return None

        if screenshot:
            self.screenshot()
        if self.appear(self.I_CHAT_CLOSE_BUTTON):
            self.ui_click_until_disappear(self.I_CHAT_CLOSE_BUTTON, interval=2)
        text_pos = self.O_SE_NO_PASS.ocr(self.device.image)
        if text_pos != (0, 0, 0, 0):
            # 如果能找得到 未通关 ，那可以挑战
            layer = confirm_layer(self.O_SE_JADE, text_pos)
            if layer:
                self.C_SE_CLICK_LAYER.roi_front = text_pos
                self.click(self.C_SE_CLICK_LAYER, interval=1)
                return layer
            else:
                return None

        else:
            # 如果不是就向下滑动，继续找或者是判断
            last_text_pos = self.O_SE_NO_PASS_LAST.ocr(self.device.image)
            if last_text_pos != (0, 0, 0, 0):
                # 如果是后面找得到
                layer = confirm_layer(self.O_SE_JADE, last_text_pos)

                # 有个bug 十层的发现不了
                if not layer and last_text_pos[1] > 520:
                    layer = 10

                if layer:
                    self.C_SE_CLICK_LAYER.roi_front = last_text_pos
                    self.click(self.C_SE_CLICK_LAYER, interval=1)
                    return layer
                else:
                    return None

            else:
                # 如果不是就一直滑动
                self.swipe(self.S_SE_DOWN_SEIPE, interval=3)
                time.sleep(2)

    def click_battle(self) -> bool:
        timer = Timer(15).start()
        clicked = False
        while not timer.reached():
            self.screenshot()
            if clicked and not self.appear(self.I_SE_FIRE):
                return True
            if self.appear_then_click(self.I_SE_FIRE, interval=1):
                clicked = True
        return False

    def battle_wait(self, random_click_swipt_enable: bool) -> bool:
        # 重写
        self.device.stuck_record_add('BATTLE_STATUS_S')
        self.device.click_record_clear()
        # 战斗过程 随机点击和滑动 防封
        logger.info("Start battle process")
        while 1:
            self.screenshot()
            if self.appear(self.I_SE_BATTLE_WIN):
                logger.info('Win battle')
                self.ui_click_until_disappear(self.I_SE_BATTLE_WIN, interval=2)
                return True
            if self.appear_then_click(self.I_WIN, interval=1):
                continue
            if self.appear(self.I_REWARD):
                logger.info('Win battle')
                self.ui_click_until_disappear(self.I_REWARD)
                return True

            if self.appear(self.I_FALSE):
                logger.warning('False battle')
                self.ui_click_until_disappear(self.I_FALSE)
                return False

    def _schedule_monday(self, now: datetime, *, today: bool = False) -> None:
        # 沿用周一 08:00 前不可挑战的限制，避免配置过早导致重复调度。
        monday = now.date() if today else now.date() + timedelta(days=7 - now.weekday())
        planned = datetime.combine(monday, self.config.secret.secret_config.secret_monday_time)
        target = max(planned, planned.replace(hour=8, minute=0, second=0, microsecond=0))
        self.set_next_run(task='Secret', target=target, server=False, todo_completed=not today)

    def check_time(self) -> None:
        now = datetime.now()
        if now.weekday() == 0 and now.hour < 8:
            self._schedule_monday(now, today=True)
            raise TaskEnd('Secret')


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = ScriptTask(c, d)
    t.screenshot()

    t.run()
    # t.find_battle(False)
