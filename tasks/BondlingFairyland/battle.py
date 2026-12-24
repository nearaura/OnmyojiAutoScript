# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
from datetime import timedelta, datetime

import random

from module.atom.image import RuleImage
from module.atom.ocr import RuleOcr
from module.base.timer import Timer
from module.exception import GameStuckError
from module.server.i18n import I18n
from tasks.BondlingFairyland.config import BondlingMode
from tasks.Component.Costume.config import BattleType
from tasks.Component.GeneralBattle.general_battle import GeneralBattle
from tasks.BondlingFairyland.assets import BondlingFairylandAssets
from tasks.BondlingFairyland.config_battle import BattleConfig

from module.logger import logger




class BondlingBattle(GeneralBattle, BondlingFairylandAssets):

    def run_battle(self, battle_config: BattleConfig, limit_count: int = None) -> bool:
        """
        :return: 如果结契成功返回True，否则返回False
        """
        logger.hr("General battle start", 2)
        self.current_count += 1
        logger.info(f'Current tasks: {I18n.trans_zh_cn(self.config.task.command)}')
        logger.info(f'Current count: {self.current_count} / {limit_count}')
        if getattr(self, '_currency_based_count_limit', False):
            logger.info(f'契灵计算局数进度 {self.current_count}/{self.limit_count}')

        task_run_time = datetime.now() - self.start_time
        # 格式化时间，只保留整数部分的秒
        task_run_time_seconds = timedelta(seconds=int(task_run_time.total_seconds()))
        logger.info(f'Current times: {task_run_time_seconds} / {self.limit_time}')

        if self.check_load():
            # 首先要判断进入战斗的界面
            self.green_mark(battle_config.green_enable, battle_config.green_mark)

        # 进入战斗过程
        return self.catch_battle_wait(battle_config.random_click_swipt_enable)


    _solo_confirm_pending = False

    def _confirm_solo_entry(self):
        if not self._solo_confirm_pending:
            return False
        for button in (self.I_UI_CONFIRM, self.I_UI_CONFIRM_SAMLL):
            if self.appear(button):
                self.click(button)
                self._solo_confirm_pending = False
                logger.info('Confirmed solo bondling battle entry')
                return True
        return False

    def check_load(self) -> bool:
        """
        检查战斗时候的加载动画
        如何是还在加载种，有那个要准备的按钮，就返回True
        如果已经进入战斗了，就返回False
        :return:
        """
        poll = Timer(3).start()
        connecting = Timer(30)
        prompt = RuleOcr(roi=(610, 339, 155, 44), area=(610, 339, 155, 44),
                         mode="Single", method="Default", keyword="", name="bondling_connecting")
        while 1:
            self.screenshot()
            if self.appear(self.I_BUFF):
                self._solo_confirm_pending = False
                return True
            if self.appear(self.I_EXIT):
                self._solo_confirm_pending = False
                return False
            # 挑战按钮消失后，确认弹窗仍可能延迟出现。
            if self._confirm_solo_entry():
                connecting.clear()
                continue
            if poll.reached_and_reset():
                if '正在连接' not in (prompt.ocr(self.device.image) or ''):
                    connecting.clear()
                    continue
                if not connecting.started():
                    logger.warning('Bondling: waiting for server connection')
                if connecting.start().reached():
                    raise GameStuckError('Bondling: still connecting after 30s')

    def catch_battle_wait(self, random_click_swipt_enable: bool) -> bool:
        """
        重写一个 战斗等待
        :return: 如果捕获成功返回True，否则返回False
        """
        self.device.stuck_record_add('BATTLE_STATUS_S')
        self.device.click_record_clear()
        # 仅当配置了非默认战斗主题（如藏金台阁）时才启用默认结束页兜底
        if self.config.global_game.costume_config.costume_battle_type != BattleType.COSTUME_BATTLE_DEFAULT:
            # 契灵结束页兜底模板：独立对象，不受战斗主题替换影响
            I_BOND_END = RuleImage(
                roi_front=(385, 47, 100, 100),
                roi_back=(296, 33, 414, 224),
                threshold=0.8,
                method="Template matching",
                file="./tasks/Component/GeneralBattle/gb/gb_win.png",
            )
        else:
            I_BOND_END = None
        # 有时候 只会点击 获得奖励和开始战斗
        # 战斗过程 随机点击和滑动 防封
        logger.info("Start battle process")
        win: bool = False
        bondling_mode = self.config.bondling_fairyland.bondling_config.bondling_mode
        cap_again = bondling_mode in [BondlingMode.MODE3, BondlingMode.MODE4]
        cap_cnt, max_cap = 0, 10
        while 1:
            # 捕获次数超过最大次数限制, 则不再进行捕获
            if cap_cnt >= max_cap:
                cap_again = False
            self.screenshot()
            # 如果捕获成功
            if self.appear_then_click(self.I_CAP_SUCCESS, action=self.C_CAP_SUCCESS,  interval=1):
                win = True
            # 连续结契捕获失败
            if self.appear_then_click(self.I_CAP_FAILURE, action=self.C_CAP_SUCCESS, interval=1):
                win = False
            # 非连续结契且单次抓捕失败
            if not cap_again and self.appear_then_click(self.I_BATTLE_FAIL_ABANDON, interval=1):
                win = False
            # 连续结契则继续结契
            if cap_again and self.appear_then_click(self.I_CAP_AGAIN, interval=1):
                self.device.click_record_clear()  # 需要10次结契因此清空点击记录
                cap_cnt += 1
                continue
            # 如果领奖励
            if self.appear(self.I_REWARD, threshold=0.6):
                break
            if self.appear_then_click(self.I_WIN, threshold=0.6, interval=1):
                continue
            if I_BOND_END is not None and self.appear_then_click(I_BOND_END, threshold=0.6, interval=1.5):
                continue
            if self.appear_then_click(self.I_BATTLE_SUCCESS, threshold=0.6, interval=1):
                continue
            if self.appear_then_click(self.I_BATTLE_FAIL, threshold=0.6, interval=1):
                continue
            # 如果开启战斗过程随机滑动
            if random_click_swipt_enable:
                self.random_click_swipt()

        # 确定获得奖励 无论是胜利还是失败
        if win:
            logger.info("Catch success")
        else:
            logger.info("Catch failure")
        while 1:
            self.screenshot()
            # 如果出现领奖励
            action_click = random.choice([self.C_REWARD_1, self.C_REWARD_2, self.C_REWARD_3])
            if self.appear_then_click(self.I_REWARD, action=action_click, interval=1.5):
                continue
            if self.appear_then_click(self.I_WIN, threshold=0.6, interval=1):
                continue
            if I_BOND_END is not None and self.appear_then_click(I_BOND_END, threshold=0.6, interval=1.5):
                continue
            if self.appear_then_click(self.I_BATTLE_SUCCESS, threshold=0.6, interval=1):
                continue
            if self.appear_then_click(self.I_BATTLE_FAIL_ABANDON, interval=1):
                continue
            if self.appear_then_click(self.I_BATTLE_FAIL, threshold=0.6, interval=1):
                continue
            if not self.appear(self.I_REWARD):
                break
        logger.info("Get reward")
        return win
