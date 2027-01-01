# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import time
import random
import re
import difflib
from time import sleep

import cv2
from module.atom.ocr import RuleOcr
from module.base.timer import Timer

from module.base.utils import get_color, color_similar
from tasks.base_task import BaseTask
from tasks.Component.GeneralBattle.config_general_battle import GreenMarkType, GreenMarkEnum, GeneralBattleConfig
from tasks.Component.GeneralBattle.assets import GeneralBattleAssets
from tasks.Component.GeneralBattle.config_general_battle import GreenMarkType, GreenMarkEnum, GeneralBattleConfig
from tasks.Component.GeneralBuff.config_buff import BuffClass
from tasks.Component.GeneralBuff.general_buff import GeneralBuff
from tasks.Component.GeneralBattle.battle_wait import BattleWait

from module.logger import logger


class GeneralBattle(BattleWait, GeneralBuff):
    """
    使用这个通用的战斗必须要求这个任务的config有config_general_battle
    """
    O_PRE_BATTLE_PRESET = RuleOcr(
        roi=(620, 480, 660, 230), area=(620, 480, 660, 230),
        mode="Full", method="Default", keyword="队伍预设", name="pre_battle_preset",
    )
    O_PRE_BATTLE_DEPLOY = RuleOcr(
        roi=(540, 400, 540, 200), area=(540, 400, 540, 200),
        mode="Full", method="Default", keyword="出战", name="pre_battle_deploy",
    )
    O_PRE_BATTLE_SOUL_DIFF = RuleOcr(
        roi=(380, 210, 540, 200), area=(380, 210, 540, 200),
        mode="Full", method="Default", keyword="自动装配御魂", name="pre_battle_soul_diff",
    )
    O_PRE_BATTLE_GROUP = RuleOcr(
        roi=(637, 174, 115, 360), area=(637, 174, 115, 360),
        mode="Full", method="Default", keyword="", name="pre_battle_group",
    )
    O_PRE_BATTLE_TEAM_NUM = RuleOcr(
        roi=(786, 176, 34, 286), area=(786, 176, 34, 286),
        mode="Single", method="Default", keyword="", name="pre_battle_team_num",
    )
    O_PRE_BATTLE_CONFIRM = RuleOcr(
        roi=(380, 360, 540, 140), area=(380, 360, 540, 140),
        mode="Full", method="Default", keyword="确定", name="pre_battle_confirm",
    )

    def run_general_battle(self, config: GeneralBattleConfig = None, buff: BuffClass or list[BuffClass] = None) -> bool:
        """
        运行脚本
        :return:
        """
        logger.hr("General battle start", 2)
        if config is None:
            config = GeneralBattleConfig()
        # 本人选择的策略是只要进来了就算一次，不管是不是打完了
        # 战斗统计
        self.current_count += 1
        logger.info(f"Current count: {self.current_count}")
        # 战前设置
        self.battle_before(buff, config)
        # 绿标
        if self.is_in_battle(False):
            self.green_mark(config.green_enable, config.green_mark)
        # 战中设置
        win = self.battle_wait(random_click_swipt_enable=config.random_click_swipt_enable)
        if win:
            return True
        else:
            return False

    def battle_before(self, buff: BuffClass | list[BuffClass], config: GeneralBattleConfig, timeout: float = 5) -> bool:
        """战斗前设置
        :return: True:进入战斗或点击了准备按钮且识别不到准备按钮了 False:超过timeout s还没有进入战斗且没有点击过准备
        """
        timeout_timer = Timer(timeout).start()
        confed = False
        while not timeout_timer.reached():
            self.screenshot()
            if self.is_in_real_battle(False):  # 战斗阶段
                return True
            if self.appear_then_click(self.I_DISABLE_7DAYS_DIFF_SOUL, interval=0.6):  # 关闭御魂不一致提示
                continue
            if self.appear_then_click(self.I_CONFIRM_CLOSE_DIFF_SOUL, interval=0.6):  # 确认关闭御魂不一致提示
                continue
            if self.is_in_prepare(False):  # 战斗准备阶段
                if not getattr(config, 'lock_team_enable', False):  # 没有锁定阵容
                    if self.current_count == 1 and not confed:  # 第一次战斗且是本次第一次配置
                        if not getattr(self, '_pre_battle_preset_done', False):
                            if getattr(config, 'preset_enable', False):
                                self.switch_preset_team(True, config.preset_group, config.preset_team)
                            elif getattr(config, 'pre_battle_preset_enable', False):
                                logger.info('Pre-battle preset unavailable, fallback to prepare-screen preset')
                                self.switch_preset_team(True, config.preset_group, config.preset_team)
                        self.check_and_open_buff(buff)
                        confed = True
                    # 点击准备(锁定阵容自动点准备,不锁定阵容前面也已经配置完毕需要点准备)
                    if self.appear_then_click(self.I_PREPARE_HIGHLIGHT, interval=0.8):
                        continue
                continue
            # 未知界面, 既不是准备界面也不是战斗界面
            # logger.info('Wait for preparation page')  # 这玩意刷屏
            sleep(random.uniform(0.4, 0.8))
        return False

    def run_general_battle_back(self, config: GeneralBattleConfig = None, exit_four: bool = False) -> bool:
        """
        进入挑战然后直接返回
        :param config:
        :return:
        """
        # 如果没有锁定队伍那么在点击准备后才退出的,退四的话就直接退出
        if not config.lock_team_enable and not exit_four:
            # 点击准备按钮
            self.wait_until_appear(self.I_PREPARE_HIGHLIGHT, wait_time=5)
            while 1:
                self.screenshot()
                if self.appear_then_click(self.I_PREPARE_HIGHLIGHT, interval=1.5):
                    continue
                if not (self.appear(self.I_PRESET) or self.appear(self.I_PRESET_WIT_NUMBER)):
                    break
            logger.info(f"Click {self.I_PREPARE_HIGHLIGHT.name}")

        # 点击返回
        while 1:
            self.screenshot()
            if self.appear_then_click(self.I_EXIT, interval=1.5):
                continue
            if self.appear(self.I_UI_CONFIRM):
                break
        logger.info(f"Click {self.I_EXIT.name}")

        # 点击返回确认
        while 1:
            self.screenshot()
            if self.appear_then_click(self.I_UI_CONFIRM, interval=1.5):
                continue
            if self.appear(self.I_FALSE):
                break
        logger.info(f"Click {self.I_UI_CONFIRM.name}")

        # 点击失败确认
        self.wait_until_appear(self.I_FALSE)
        while 1:
            self.screenshot()
            if self.appear_then_click(self.I_FALSE, interval=1.5):
                continue
            if not self.appear(self.I_FALSE):
                break
        logger.info(f"Click {self.I_FALSE.name}")

        return True

    def exit_battle(self, skip_first: bool = False) -> bool:
        """
        在战斗的时候强制退出战斗
        :return:
        """
        if skip_first:
            self.screenshot()

        if not self.appear(self.I_EXIT):
            return False

        # 点击返回
        logger.info(f"Click {self.I_EXIT.name}")
        while 1:
            self.screenshot()
            if self.appear_then_click(self.I_EXIT, interval=1.5):
                continue
            if self.appear(self.I_UI_CONFIRM):
                break

        # 点击返回确认
        while 1:
            self.screenshot()
            if self.appear_then_click(self.I_UI_CONFIRM, interval=1.5):
                continue
            if self.appear_then_click(self.I_FALSE, interval=1.5):
                continue
            if not self.appear(self.I_EXIT):
                break

        return True

    def battle_wait(self, random_click_swipt_enable: bool) -> bool:
        """
        等待战斗结束 ！！！
        很重要 这个函数是原先写的， 优化版本在tasks/Secret/script_task下。本着不改动原先的代码的原则，所以就不改了
        :param random_click_swipt_enable:
        :return:
        """
        # 有的时候是长战斗，需要在设置stuck检测为长战斗
        # 但是无需取消设置，因为如果有点击或者滑动的话 handle_control_check会自行取消掉
        self.device.stuck_record_add('BATTLE_STATUS_S')
        self.device.click_record_clear()
        # 战斗过程 随机点击和滑动 防封
        logger.info("Start battle process")
        win: bool = False
        while 1:
            self.screenshot()
            # 如果出现赢 就点击, 第二个是针对封魔的图片
            if self.appear(self.I_WIN, threshold=0.8) or self.appear(self.I_DE_WIN):
                logger.info("Battle result is win")
                if self.appear(self.I_DE_WIN):
                    self.ui_click_until_disappear(self.I_DE_WIN)
                win = True
                break

            # 如果出现失败 就点击，返回False
            if self.appear(self.I_FALSE, threshold=0.8):
                logger.info("Battle result is false")
                win = False
                break

            # 如果领奖励
            if self.appear(self.I_REWARD, threshold=0.6):
                win = True
                break

            # 如果领奖励出现金币
            if self.appear(self.I_REWARD_GOLD, threshold=0.8):
                win = True
                break
            # 如果开启战斗过程随机滑动
            if random_click_swipt_enable:
                self.random_click_swipt()

        # 再次确认战斗结果
        logger.info("Reconfirm the results of the battle")
        while 1:
            self.screenshot()
            if win:
                # 点击赢了
                action_click = random.choice([self.C_WIN_1, self.C_WIN_2, self.C_WIN_3])
                if self.appear_then_click(self.I_WIN, action=action_click, interval=0.5):
                    continue
                if not self.appear(self.I_WIN):
                    break
            else:
                # 如果失败且 点击失败后
                if self.appear_then_click(self.I_FALSE, threshold=0.6):
                    continue
                if not self.appear(self.I_FALSE, threshold=0.6):
                    return False
        # 最后保证能点击 获得奖励
        if not self.wait_until_appear(self.I_REWARD, wait_time=10):
            if not self.appear(self.I_STATISTICS):
                # 有些的战斗没有下面的奖励，所以直接返回
                logger.info("There is no reward, Exit battle")
                return win
        logger.info("Get reward")
        while 1:
            self.screenshot()

            if self.appear(self.I_OVER_GHOST):
                self.click(self.I_OVER_GHOST)
                continue

            # 如果出现领奖励
            action_click = random.choice([self.C_REWARD_1, self.C_REWARD_2, self.C_REWARD_3])
            if (self.appear_then_click(self.I_REWARD, action=action_click, interval=1.5) or
                self.appear_then_click(self.I_REWARD_GOLD, action=action_click, interval=1.5)#  or
                # self.appear_then_click(self.I_REWARD_STATISTICS, action=action_click, interval=1.5) or
                # self.appear_then_click(self.I_REWARD_PURPLE_SNAKE_SKIN, action=action_click, interval=1.5) or
                # self.appear_then_click(self.I_REWARD_GOLD_SNAKE_SKIN, action=action_click, interval=1.5) or
                # self.appear_then_click(self.I_REWARD_EXP_SOUL_4, action=action_click, interval=1.5) or
                # self.appear_then_click(self.I_REWARD_SOUL_5, action=action_click, interval=1.5) or
                # self.appear_then_click(self.I_REWARD_SOUL_6, action=action_click, interval=1.5)
                ):
                continue
            if self._hook_special_reward():
                continue
            if (not self.appear(self.I_REWARD) and
                not self.appear(self.I_REWARD_GOLD)  # and
                # not self.appear(self.I_REWARD_STATISTICS) and
                # not self.appear(self.I_REWARD_PURPLE_SNAKE_SKIN) and
                # not self.appear(self.I_REWARD_GOLD_SNAKE_SKIN) and
                # not self.appear(self.I_REWARD_EXP_SOUL_4) and
                # not self.appear(self.I_REWARD_SOUL_5) and
                # not self.appear(self.I_REWARD_SOUL_6)
                ):
                break

        return win

    def battle_wait_v2(self, random_click_swipt_enable: bool) -> bool:
        """
        第二版战斗等待，参考 Orochi 和 Secret 的优化版本。
        :return: 胜利返回 True，失败返回 False
        """
        # 统一点击名称，防止 GameTooManyClickError 误报
        self.C_REWARD_1.name, self.C_REWARD_2.name, self.C_REWARD_3.name = 'C_REWARD', 'C_REWARD', 'C_REWARD'
        self.device.stuck_record_add('BATTLE_STATUS_S')
        self.device.click_record_clear()

        logger.info("Start battle process")
        while 1:
            self.screenshot()
            # 出现赢的鼓，点击直到消失
            if self.appear_then_click(self.I_WIN, interval=0.8):
                continue
            # 逢魔胜利图
            if self.appear(self.I_DE_WIN):
                self.ui_click_until_disappear(self.I_DE_WIN)
                continue
            if self.appear(self.I_FALSE, threshold=0.8):
                logger.warning('False battle')
                self.ui_click_until_disappear(self.I_FALSE)
                return False
            appear_ghost, appear_reward, appear_gold = (
                self.appear(self.I_GREED_GHOST),
                self.appear(self.I_REWARD),
                self.appear(self.I_REWARD_GOLD)
            )
            if appear_ghost or appear_reward or appear_gold:
                logger.info('Win battle')
                timer = Timer(20).start()
                while 1:
                    self.screenshot()

                    _appear_ghost, _appear_reward, _appear_gold = (
                        self.appear(self.I_GREED_GHOST, threshold=0.6),
                        self.appear(self.I_REWARD),
                        self.appear(self.I_REWARD_GOLD)
                    )
                    # logger.info(f'_appear_ghost: {_appear_ghost} _appear_reward: {_appear_reward} _appear_gold: {_appear_gold}')
                    if any([_appear_ghost, _appear_reward, _appear_gold]):
                        action_click = random.choice([self.C_REWARD_1, self.C_REWARD_2, self.C_REWARD_3])
                        self.click(action_click, interval=1.5)
                    else:
                        logger.info('Battle done')
                        return True
                    if self._hook_special_reward():
                        continue
                    if timer.reached_and_reset():
                        logger.warning('battle ')
                        break
            # 随机滑动
            if random_click_swipt_enable:
                self.random_click_swipt()
        return False

    def _hook_special_reward(self) -> bool:
        """
        For overwrite https://github.com/runhey/OnmyojiAutoScript/issues/1580
        """
        return False

    def green_mark(self, enable: bool = False, mark_mode: GreenMarkType = GreenMarkType.GREEN_MAIN,
                   green_mark_type: GreenMarkEnum = GreenMarkEnum.CHOOSE, green_mark_name: str = ''):
        """
        绿标， 如果不使能就直接返回
        :param enable:
        :param mark_mode:绿标目标位置
        :param green_mark_type: 按坐标还是按式神名点击
        :param green_mark_name: 式神名，仅 green_mark_type 为 NAME 时生效
        :return:
        """
        if not enable:
            return
        logger.info("Green is enable")
        self.device.screenshot_interval_set()
        match green_mark_type:
            case GreenMarkEnum.CHOOSE:
                self.green_mark_choose(mark_mode)
            case GreenMarkEnum.NAME:
                self.green_mark_name(green_mark_name)
        self.device.screenshot_interval_set('combat')

    def green_mark_choose(self, mark_mode: GreenMarkType = GreenMarkType.GREEN_MAIN):
        x, y = None, None
        match mark_mode:
            case GreenMarkType.GREEN_LEFT1:
                x, y = self.C_GREEN_LEFT_1.coord()
                logger.info("Green left 1")
            case GreenMarkType.GREEN_LEFT2:
                x, y = self.C_GREEN_LEFT_2.coord()
                logger.info("Green left 2")
            case GreenMarkType.GREEN_LEFT3:
                x, y = self.C_GREEN_LEFT_3.coord()
                logger.info("Green left 3")
            case GreenMarkType.GREEN_LEFT4:
                x, y = self.C_GREEN_LEFT_4.coord()
                logger.info("Green left 4")
            case GreenMarkType.GREEN_LEFT5:
                x, y = self.C_GREEN_LEFT_5.coord()
                logger.info("Green left 5")
            case GreenMarkType.GREEN_MAIN:
                x, y = self.C_GREEN_MAIN.coord()
                logger.info("Green main")
        while 1:
            self.screenshot()
            if not self.appear(self.I_PREPARE_HIGHLIGHT):
                break
        if self.appear_then_click(self.I_LOCAL):
            time.sleep(0.3)
        self.device.click(x, y)

    def green_mark_name(self, name: str = ''):
        if name == '':
            logger.warning("Green mark name is empty")
            return
        timeout_timer = Timer(6).start()
        best = {'name': '', 'x': -1, 'y': -1, 'similarity': 0.0}
        while not timeout_timer.reached():
            self.screenshot()
            results = self.O_GREEN_MARK_AREA.detect_and_ocr(self.device.image)
            for ret in results:
                similarity = difflib.SequenceMatcher(None, ret.ocr_text, name).ratio()
                if similarity > best['similarity']:
                    x = self.O_GREEN_MARK_AREA.roi[0] + ret.box[0, 0] + 5
                    y = self.O_GREEN_MARK_AREA.roi[1] + ret.box[0, 1] + 30
                    x = 1280 if x > 1280 else x
                    y = 720 if y > 720 else y
                    best = {'name': ret.ocr_text, 'x': x, 'y': y, 'similarity': similarity}
            if best['similarity'] > 0.5:
                logger.info(f'Green name success, text: {best["name"]}[{best["similarity"]:.2f}]')
                self.device.click(best['x'], best['y'], control_name=best['name'])
                return
        logger.warning(f'Green name failed, best text: {best["name"]}[{best["similarity"]:.2f}]')

    def switch_preset_team(self, enable: bool = False, preset_group: int = 1, preset_team: int = 1):
        """
        切换预设的队伍， 要求是在不锁定队伍时的情况下
        :param enable:
        :param preset_group:
        :param preset_team:
        :return:
        """
        if not enable:
            logger.info("Preset is disable")
            return None

        logger.info("Preset is enable")
        # 点击预设按钮
        while 1:
            self.screenshot()

            if self.appear(self.I_PRESET_ENSURE):
                break
            # 首个队伍没有满足5个式神，未出现预设按钮的情况下跳出循环
            if self.appear(self.I_PRESENT_LESS_THAN_5):
                break
            if self.appear_then_click(self.I_PRESET, threshold=0.8, interval=1):
                continue
            if self.appear_then_click(self.I_PRESET_WIT_NUMBER, threshold=0.8, interval=1):
                continue
            if self.ocr_appear(self.O_PRESET):
                self.click(self.O_PRESET, interval=1)
                continue
            if self.ocr_appear(self.O_PRESET_FULL):
                self.click(self.O_PRESET_FULL, interval=1)
                continue
        logger.info("Click preset button")

        def get_unselect_color(tmp1, tmp2, tmp3, size):
            # 获取未选择分组的颜色，3组之中必定存在两个颜色相似
            # area 参数格式是（x1,y1,x2,y2）
            color_1 = get_color(self.device.image,
                                (tmp1.roi_back[0], tmp1.roi_back[1],
                                 tmp1.roi_back[0] + size[0], tmp1.roi_back[1] + size[1]))
            color_2 = get_color(self.device.image,
                                (tmp2.roi_back[0], tmp2.roi_back[1],
                                 tmp2.roi_back[0] + size[0], tmp2.roi_back[1] + size[1]))
            color_3 = get_color(self.device.image,
                                (tmp3.roi_back[0], tmp3.roi_back[1],
                                 tmp3.roi_back[0] + size[0], tmp3.roi_back[1] + size[1]))

            if color_similar(color_1, color_2):
                return color_1
            if color_similar(color_2, color_3):
                return color_2
            return color_3

        # 选择预设组
        tmp = self.__getattribute__("C_PRESET_GROUP_" + str(preset_group))
        if tmp is None:
            tmp = self.C_PRESET_GROUP_1
        color_size = [self.C_PRESET_GROUP_1.roi_back[2],
                      self.C_PRESET_GROUP_1.roi_back[3]]
        # unselected_color = get_unselect_color(self.C_PRESET_GROUP_1, self.C_PRESET_GROUP_2, self.C_PRESET_GROUP_3, size=color_size)
        # 考虑到有些预设组没有预设，所以这里取一个比较固定的颜色
        unselected_color = (224.9, 208.3, 187.4)
        while True:
            self.screenshot()
            color_tmp = get_color(self.device.image,
                                  (tmp.roi_back[0], tmp.roi_back[1], tmp.roi_back[0] + color_size[0],
                                   tmp.roi_back[1] + color_size[1]))
            if color_similar(color_tmp, unselected_color):
                self.click(tmp, interval=0.2)
                continue
            break

        logger.info("Select preset group")

        # 选择预设的队伍
        time.sleep(0.5)
        tmp = self.__getattribute__("C_PRESET_TEAM_" + str(preset_team))
        if tmp is None:
            tmp = self.C_PRESET_TEAM_1
        color_size = [5, 5]
        # unselected_color = get_unselect_color(self.C_PRESET_TEAM_1, self.C_PRESET_TEAM_2, self.C_PRESET_TEAM_3, size=color_size )
        unselected_color = (216.8, 185.0, 146.8)
        while True:
            self.screenshot()
            color_tmp = get_color(self.device.image,
                                  (tmp.roi_back[0], tmp.roi_back[1], tmp.roi_back[0] + color_size[0],
                                   tmp.roi_back[1] + color_size[1]))
            if color_similar(color_tmp, unselected_color):
                self.click(tmp, interval=0.2)
                continue
            break

        self.click(tmp)
        logger.info("Select preset team")

        # 点击预设确认
        self.wait_until_appear(self.I_PRESET_ENSURE, wait_time=1)
        click_timer = Timer(10).start()
        while 1:
            self.screenshot()
            if click_timer.reached():
                logger.warning("Switch preset failure")
            if not self.appear(self.I_PRESET_ENSURE):
                break
            if self.appear_then_click(self.I_PRESET_ENSURE, threshold=0.8, interval=1):
                continue
        logger.info("Click preset ensure")
        return None

    def _locate_pre_battle_preset_entry(self):
        """使用仓库标准 RuleOcr.detect_and_ocr 定位「队伍预设」入口，避免合并文本误点「式神录」。"""
        boxed = self.O_PRE_BATTLE_PRESET.detect_and_ocr(self.device.image)
        if not boxed:
            return None
        ox, oy = self.O_PRE_BATTLE_PRESET.roi[0], self.O_PRE_BATTLE_PRESET.roi[1]
        for item in boxed:
            text = item.ocr_text or ''
            idx = text.find('队伍预设')
            if idx < 0:
                continue
            bx1 = float(item.box[0, 0]) + ox
            bx2 = float(item.box[1, 0]) + ox
            by1 = float(item.box[0, 1]) + oy
            by2 = float(item.box[2, 1]) + oy
            ratio = (idx + 2.0) / max(1, len(text))
            cx = int(round(bx1 + (bx2 - bx1) * ratio))
            cy = int(round((by1 + by2) * 0.5))
            return cx, cy
        return None

    def _pre_battle_popup_message(self) -> tuple[str | None, bool]:
        """检查战前预设弹窗确认框文案，返回 (确认框类型: 'soul_diff'|'contract_replace'|None, 是否未选择预设提示)。"""
        boxed = self.O_PRE_BATTLE_SOUL_DIFF.detect_and_ocr(self.device.image)
        texts = [(it.ocr_text or '') for it in (boxed or [])]
        if any('请先选择一个预设' in txt for txt in texts):
            return None, True
        popup_kind = None
        if any(('自动装配御魂' in txt or '御魂不一致' in txt) for txt in texts):
            popup_kind = 'soul_diff'
        elif any(('契灵已装配' in txt or '其他阴阳师' in txt) for txt in texts):
            popup_kind = 'contract_replace'
        if popup_kind is None:
            return None, False
        if self.O_PRE_BATTLE_CONFIRM.ocr(self.device.image) != (0, 0, 0, 0):
            return popup_kind, False
        return None, False

    def _is_soul_diff_popup(self) -> bool:
        """精确校验「自动装配御魂 / 御魂不一致」文案并确认「确定」按钮存在，避免 RuleOcr 模糊匹配误触发。"""
        popup_kind, _ = self._pre_battle_popup_message()
        return popup_kind == 'soul_diff'

    def _open_pre_battle_preset_modal(self, s: float):
        """打开战前「队伍预设」弹窗，返回 (has_deploy, deploy_btn, gx, g_bottom_y) 或 None。

        优先识别「出战」按钮作为锚点；若弹窗无「出战」（如永生之海），则退回以左侧分组列为锚点。
        """
        ih, iw = self.device.image.shape[:2]
        entry = self._locate_pre_battle_preset_entry()
        if entry is None:
            logger.warning('Pre-battle team preset button not found, will fallback to prepare-screen preset')
            return None
        ex, ey = entry[0], max(0, entry[1] - int(round(16 * s)))
        logger.info(f'Click pre-battle team preset at ({ex}, {ey})')
        self.device.click(ex, ey)

        grp_roi = [
            max(0, int(round(390 * s))),
            max(0, int(round(160 * s))),
            max(1, min(iw - int(round(390 * s)), int(round(160 * s)))),
            max(1, min(ih - int(round(160 * s)), int(round(380 * s)))),
        ]
        wait_timer = Timer(5.0).start()
        while not wait_timer.reached():
            self.screenshot()
            deploy_area = self.O_PRE_BATTLE_DEPLOY.ocr(self.device.image)
            if deploy_area != (0, 0, 0, 0):
                btn_x = int(round(deploy_area[0] + deploy_area[2] * 0.5))
                btn_y = int(round(deploy_area[1] + deploy_area[3] * 0.5))
                gx = max(0, min(iw - 1, btn_x - int(round(261 * s))))
                g_bottom_y = max(0, btn_y - int(round(17 * s)))
                return True, (btn_x, btn_y), gx, g_bottom_y

            self.O_PRE_BATTLE_GROUP.roi = grp_roi
            boxed = self.O_PRE_BATTLE_GROUP.detect_and_ocr(self.device.image)
            if boxed and len(boxed) >= 3:
                # 再确认一次是否存在「出战」，避免渲染延迟误判为无「出战」模式
                deploy_area = self.O_PRE_BATTLE_DEPLOY.ocr(self.device.image)
                if deploy_area != (0, 0, 0, 0):
                    btn_x = int(round(deploy_area[0] + deploy_area[2] * 0.5))
                    btn_y = int(round(deploy_area[1] + deploy_area[3] * 0.5))
                    gx = max(0, min(iw - 1, btn_x - int(round(261 * s))))
                    g_bottom_y = max(0, btn_y - int(round(17 * s)))
                    return True, (btn_x, btn_y), gx, g_bottom_y
                ox, oy = grp_roi[0], grp_roi[1]
                centers_x = sorted(float(it.box[0, 0] + it.box[2, 0]) * 0.5 + ox for it in boxed)
                centers_y = [float(it.box[0, 1] + it.box[2, 1]) * 0.5 + oy for it in boxed]
                gx = int(round(centers_x[len(centers_x) // 2]))
                g_bottom_y = int(round(max(centers_y)))
                logger.info('Pre-battle preset modal has no 出战 button, fallback to hexagon soul-equip mode')
                return False, None, gx, g_bottom_y

        logger.warning('Pre-battle team preset modal did not open')
        return None

    def _set_pre_battle_group_roi(self, gx: int, g_bottom_y: int, s: float) -> None:
        ih, iw = self.device.image.shape[:2]
        roi_x = max(0, gx - int(round(56 * s)))
        roi_y = max(0, g_bottom_y - int(round(335 * s)))
        roi_w = max(1, min(iw - roi_x, int(round(115 * s))))
        roi_h = max(1, min(ih - roi_y, int(round(360 * s))))
        self.O_PRE_BATTLE_GROUP.roi = [roi_x, roi_y, roi_w, roi_h]

    def _scroll_pre_battle_group_to_top(self, gx: int, g_bottom_y: int, s: float) -> None:
        """当分组超过 7 个时弹窗会记住滚动位置，先向上滑到顶确保 1..7 组坐标对齐。"""
        ih, _ = self.device.image.shape[:2]
        self._set_pre_battle_group_roi(gx, g_bottom_y, s)
        top_y = max(0, g_bottom_y - int(round(275 * s)))
        bot_y = min(ih - 1, max(0, g_bottom_y - int(round(25 * s))))
        prev_text = None
        for _ in range(5):
            boxed = self.O_PRE_BATTLE_GROUP.detect_and_ocr(self.device.image)
            cur_text = tuple((it.ocr_text or '').strip() for it in (boxed or []))
            if cur_text and cur_text == prev_text:
                break
            prev_text = cur_text
            self.device.swipe(p1=(gx, top_y), p2=(gx, bot_y))
            wait_scroll = Timer(0.35).start()
            while not wait_scroll.reached():
                self.screenshot()

    def _select_pre_battle_group(self, gx: int, g_bottom_y: int, s: float, preset_group: int) -> None:
        ih, iw = self.device.image.shape[:2]
        self._scroll_pre_battle_group_to_top(gx, g_bottom_y, s)
        gy = max(0, min(ih - 1, int(round(g_bottom_y - (7 - preset_group) * 50.2 * s))))
        unselected_group_color = (226.0, 209.0, 188.0)
        sample_area = (
            max(0, gx - int(round(48 * s))),
            max(0, gy - int(round(6 * s))),
            min(iw - 1, gx - int(round(38 * s))),
            min(ih - 1, gy + int(round(6 * s))),
        )
        logger.info(f'Select pre-battle preset group {preset_group} at ({gx}, {gy})')
        group_timer = Timer(2.0).start()
        click_timer = Timer(0.35)
        while not group_timer.reached():
            self.screenshot()
            if not color_similar(get_color(self.device.image, sample_area), unselected_group_color):
                break
            if click_timer.reached():
                self.device.click(gx, gy)
                click_timer.reset()
        group_wait = Timer(0.4).start()
        while not group_wait.reached():
            self.screenshot()

    def _find_pre_battle_team_badges(self, gx: int, g_bottom_y: int, s: float) -> dict[int, tuple[int, int]]:
        """检测右侧队伍卡片左侧深色菱形序号角标（1, 2, 3, ...），返回 {序号: (角标X, 角标Y)}。"""
        ih, iw = self.device.image.shape[:2]
        x1 = max(0, gx + int(round(94 * s)))
        x2 = min(iw, gx + int(round(128 * s)))
        y1 = max(0, g_bottom_y - int(round(350 * s)))
        y2 = min(ih, g_bottom_y + int(round(24 * s)))
        if x2 <= x1 or y2 <= y1:
            return {}
        strip = self.device.image[y1:y2, x1:x2]
        gray = cv2.cvtColor(strip, cv2.COLOR_RGB2GRAY)
        dark = (gray < 95).astype('uint8') * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, kernel)
        num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(closed)

        badges: dict[int, tuple[int, int]] = {}
        min_area, max_area = 120 * s * s, 800 * s * s
        min_dim, max_dim = 14 * s, 32 * s
        pad = max(8, int(round(12 * s)))
        for i in range(1, num_labels):
            area = stats[i, cv2.CC_STAT_AREA]
            bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
            if not (min_area <= area <= max_area and min_dim <= bw <= max_dim and min_dim <= bh <= max_dim):
                continue
            cx = x1 + int(round(centroids[i][0]))
            cy = y1 + int(round(centroids[i][1]))
            patch = self.device.image[max(0, cy - pad):min(ih, cy + pad), max(0, cx - pad):min(iw, cx + pad)]
            if patch.size == 0:
                continue
            up = cv2.resize(patch, (0, 0), fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            txt, score = self.O_PRE_BATTLE_TEAM_NUM.model.ocr_single_line(up)
            digits = re.sub(r'\D', '', txt or '')
            if digits and score >= 0.4:
                badges[int(digits)] = (cx, cy)
        return badges

    def _locate_pre_battle_team_badge(self, gx: int, g_bottom_y: int, s: float, preset_team: int):
        """按队伍左侧菱形序号角标动态滚动并定位角标中心 (cx, cy)，适配任意队伍总数（4/5/6+ 队）。"""
        ih, iw = self.device.image.shape[:2]
        sx = min(iw - 1, gx + int(round(261 * s)))
        top_y = max(0, g_bottom_y - int(round(285 * s)))
        bot_y = min(ih - 1, max(0, g_bottom_y - int(round(55 * s))))
        prev_keys = None
        for _ in range(6):
            badges = self._find_pre_battle_team_badges(gx, g_bottom_y, s)
            if not badges:
                break
            cur_keys = tuple(sorted(badges.keys()))
            logger.info(f'Visible pre-battle team badges: {list(cur_keys)}')
            if preset_team in badges:
                return badges[preset_team]
            if cur_keys == prev_keys:
                break
            prev_keys = cur_keys
            if preset_team > cur_keys[-1]:
                self.device.swipe(p1=(sx, bot_y), p2=(sx, max(0, g_bottom_y - int(round(280 * s)))))
            elif preset_team < cur_keys[0]:
                self.device.swipe(p1=(sx, top_y), p2=(sx, bot_y))
            else:
                break
            scroll_wait = Timer(0.35).start()
            while not scroll_wait.reached():
                self.screenshot()
        return None

    def _confirm_deploy_popups(self) -> bool:
        """点击「出战」后依次处理「御魂不一致」与「契灵替换」确认框，若提示未选预设则立即返回 False。"""
        confirm_timer = Timer(3.5).start()
        confirm_click_timer = Timer(0.8)
        confirmed_kinds: set[str] = set()
        while not confirm_timer.reached():
            self.screenshot()
            popup_kind, no_preset_selected = self._pre_battle_popup_message()
            if no_preset_selected:
                logger.warning('Pre-battle team preset deploy failed: 请先选择一个预设')
                return False
            if popup_kind is not None:
                if popup_kind not in confirmed_kinds or confirm_click_timer.reached():
                    logger.info(f'Pre-battle confirm popup detected ({popup_kind}), click confirm')
                    self.click(self.O_PRE_BATTLE_CONFIRM)
                    confirmed_kinds.add(popup_kind)
                    confirm_click_timer.reset()
                    confirm_timer.reset()
                continue
            if self.O_PRE_BATTLE_DEPLOY.ocr(self.device.image) == (0, 0, 0, 0):
                if confirmed_kinds:
                    logger.info(f'Pre-battle team preset applied (confirmed: {sorted(confirmed_kinds)})')
                else:
                    logger.info('Pre-battle team preset applied (souls already match)')
                return True
        logger.warning('Pre-battle team preset deploy confirmation timed out')
        return False

    def _confirm_all_ok_popups(self) -> int:
        """点击六边形箭头装配御魂后，循环确认所有带「确定」的弹窗（单式神/全队/契灵替换等）。"""
        confirmed = 0
        idle_timer = Timer(1.8).start()
        click_timer = Timer(0.7)
        while not idle_timer.reached():
            self.screenshot()
            if self.O_PRE_BATTLE_CONFIRM.ocr(self.device.image) != (0, 0, 0, 0):
                if click_timer.reached():
                    logger.info(f'Pre-battle preset confirm popup detected, click confirm (#{confirmed + 1})')
                    self.click(self.O_PRE_BATTLE_CONFIRM)
                    confirmed += 1
                    click_timer.reset()
                    idle_timer = Timer(1.5).start()
                continue
        return confirmed

    def _close_pre_battle_modal(self, gx: int, g_bottom_y: int, s: float) -> None:
        """无「出战」按钮的弹窗需主动点击左侧空白关闭（动态避开层数列表）。"""
        close_x = max(0, gx - int(round(146 * s)))
        close_y = max(0, g_bottom_y)
        self._set_pre_battle_group_roi(gx, g_bottom_y, s)
        close_timer = Timer(3.0).start()
        click_timer = Timer(0.6)
        while not close_timer.reached():
            self.screenshot()
            cur = self.O_PRE_BATTLE_GROUP.detect_and_ocr(self.device.image)
            if not cur or len(cur) < 3:
                return
            if click_timer.reached():
                self.device.click(close_x, close_y)
                click_timer.reset()

    def apply_pre_battle_preset_teams(self, teams: list[tuple[int, int]]) -> bool:
        """统一战前「队伍预设」入口：优先点击「出战」，无「出战」或多队场景自动改点六边形箭头装配御魂。"""
        if not teams:
            return False
        self.screenshot()
        ih, iw = self.device.image.shape[:2]
        s = ih / 720.0

        opened = self._open_pre_battle_preset_modal(s)
        if opened is None:
            return False
        has_deploy, deploy_btn, gx, g_bottom_y = opened
        use_deploy = has_deploy and len(teams) == 1
        if has_deploy and not use_deploy:
            logger.info('Multiple preset teams requested, using hexagon soul-equip mode for each team')

        all_ok = True
        prev_group = None
        for raw_group, raw_team in teams:
            group = max(1, min(7, int(raw_group)))
            team = max(1, int(raw_team))
            if group != prev_group:
                self._select_pre_battle_group(gx, g_bottom_y, s, group)
                prev_group = group

            badge = self._locate_pre_battle_team_badge(gx, g_bottom_y, s, team)
            if use_deploy and deploy_btn is not None:
                btn_x, btn_y = deploy_btn
                if badge is not None:
                    ty = max(int(round(btn_y - 315 * s)), min(int(round(btn_y - 75 * s)), badge[1] + int(round(27 * s))))
                else:
                    logger.warning(f'Pre-battle team badge {team} not found, fallback to positional estimate')
                    offset = (3 - team) * 95.0 if team <= 3 else (5 - team) * 95.0
                    ty = max(int(round(btn_y - 325 * s)), min(int(round(btn_y - 75 * s)), btn_y - int(round((offset + 110.0) * s))))
                logger.info(f'Select pre-battle preset team {team} at ({btn_x}, {ty})')
                self.device.click(btn_x, ty)
                team_wait = Timer(0.4).start()
                while not team_wait.reached():
                    self.screenshot()
                logger.info(f'Click pre-battle preset deploy at ({btn_x}, {btn_y})')
                self.device.click(btn_x, btn_y)
                all_ok = self._confirm_deploy_popups() and all_ok
            else:
                if badge is None:
                    logger.warning(f'Pre-battle team ({group}, {team}) badge not found for hexagon soul-equip')
                    all_ok = False
                    continue
                hx = min(iw - 1, badge[0] + int(round(311 * s)))
                hy = max(0, min(ih - 1, badge[1] + int(round(1 * s))))
                logger.info(f'Click pre-battle hexagon soul-equip for ({group}, {team}) at ({hx}, {hy})')
                self.device.click(hx, hy)
                confirmed = self._confirm_all_ok_popups()
                logger.info(f'Pre-battle hexagon soul-equip ({group}, {team}) done (confirmed popups: {confirmed})')

        if not use_deploy:
            self._close_pre_battle_modal(gx, g_bottom_y, s)
        return all_ok

    def switch_pre_battle_preset_team(self, enable: bool = False, preset_group: int = 1, preset_team: int = 1) -> bool:
        """战前切换「队伍预设」（优先「出战」换式神+御魂+契灵，无「出战」则自动退回六边形装配御魂）。

        适用于八岐大蛇、业原火、结界突破、契灵、爬塔活动等战前页带「队伍预设」按钮的场景，
        锁定阵容下同样可用。若当前页面找不到「队伍预设」按钮则返回 False，交由准备阶段老逻辑兜底。
        """
        self._pre_battle_preset_done = False
        if not enable:
            return False
        ok = self.apply_pre_battle_preset_teams([(preset_group, preset_team)])
        self._pre_battle_preset_done = ok
        return ok

    def random_click_swipt(self):
        if 0 <= random.randint(0, 500) <= 3:  # 百分之4的概率
            rand_type = random.randint(0, 2)
            match rand_type:
                case 0:
                    self.click(self.C_RANDOM_CLICK, interval=20)
                case 1:
                    self.swipe(self.S_BATTLE_RANDOM_LEFT, interval=20)
                case 2:
                    self.swipe(self.S_BATTLE_RANDOM_RIGHT, interval=20)
            # 重新设置为长战斗
            # self.device.stuck_record_add('BATTLE_STATUS_S')
        else:
            time.sleep(0.4)  # 这样的好像不对

    # 判断是否在战斗中
    def is_in_battle(self, is_screenshot: bool = True) -> bool:
        """
        判断是否在战斗中
        tip: 因为有friends判别, 所以即使在准备界面也会识别在战斗中
        :return:
        """
        if is_screenshot:
            self.screenshot()
        if self.appear(self.I_BATTLE_INFO) or \
                self.appear(self.I_FRIENDS) or \
                self.appear(self.I_WIN) or \
                self.appear(self.I_FALSE) or \
                self.appear(self.I_REWARD):
            return True
        else:
            return False

    def is_in_real_battle(self, is_screenshot: bool = True):
        """
        判断是否在真正的战斗中(不是战斗准备界面也不是战斗结束界面)
        :param is_screenshot:
        :return:
        """
        if is_screenshot:
            self.screenshot()
        return self.appear(self.I_BATTLE_INFO)

    def is_in_prepare(self, is_screenshot: bool = True) -> bool:
        """
        判断是否在准备中
        :return:
        """
        if is_screenshot:
            self.screenshot()
        if self.appear(self.I_BUFF):
            return True
        elif self.appear(self.I_PREPARE_HIGHLIGHT):
            return True
        elif self.appear(self.I_PREPARE_DARK):
            return True
        elif self.appear(self.I_PRESET) or self.appear(self.I_PRESET_WIT_NUMBER):
            return True
        else:
            return False

    def check_take_over_battle(self, is_screenshot: bool, config: GeneralBattleConfig) -> bool or None:
        """
        中途接入战斗，并且接管
        :return:  赢了返回True， 输了返回False, 不是在战斗中返回None
        """
        if is_screenshot:
            self.screenshot()
        if not self.is_in_battle():
            return None

        return self.run_general_battle(config=config)

    def check_lock(self, enable: bool, lock_image, unlock_image):
        """
        检测是否锁定队伍，
        :param enable:
        :param lock_image:
        :param unlock_image:
        :return:
        """
        if enable:
            logger.info("Lock team")
            while 1:
                self.screenshot()
                if self.appear(lock_image):
                    break
                if self.appear_then_click(unlock_image, interval=1):
                    continue
        else:
            logger.info("Unlock team")
            while 1:
                self.screenshot()
                if self.appear(unlock_image):
                    break
                if self.appear_then_click(lock_image, interval=1):
                    continue

    def check_and_open_buff(self, buff: BuffClass or list[BuffClass] = None):
        """
        检测是否开启buff
        :param buff:
        :return:
        """
        if not buff:
            return
        logger.info(f'Open buff {buff}')
        self.ui_click(self.I_BUFF, self.I_CLOUD, interval=2)
        if isinstance(buff, BuffClass):
            buff = [buff]
        match_method = {
            BuffClass.AWAKE: (self.awake, True),
            BuffClass.SOUL: (self.soul, True),
            BuffClass.GOLD_50: (self.gold_50, True),
            BuffClass.GOLD_100: (self.gold_100, True),
            BuffClass.EXP_50: (self.exp_50, True),
            BuffClass.EXP_100: (self.exp_100, True),
            BuffClass.AWAKE_CLOSE: (self.awake, False),
            BuffClass.SOUL_CLOSE: (self.soul, False),
            BuffClass.GOLD_50_CLOSE: (self.gold_50, False),
            BuffClass.GOLD_100_CLOSE: (self.gold_100, False),
            BuffClass.EXP_50_CLOSE: (self.exp_50, False),
            BuffClass.EXP_100_CLOSE: (self.exp_100, False),
        }
        for b in buff:
            func, is_open = match_method[b]
            func(is_open)
            time.sleep(0.1)
        logger.info(f'Open buff success')
        while 1:
            self.screenshot()
            if not self.appear(self.I_CLOUD):
                break
            if self.appear_then_click(self.I_BUFF, interval=1):
                continue
        self.ui_click_until_disappear(self.I_PREPARE_HIGHLIGHT, interval=0.8)

    def boss_mark(self, enable=True) -> bool:
        if not enable or self._boss_mark_flag:
            return False
        if self.ocr_appear(self.O_BOSS_MARK):
            self.screenshot()
            if self.ocr_appear(self.O_BOSS_MARK):
                self._boss_mark_flag = True
                logger.info('Boss marked')
                self.device.stuck_record_add('BATTLE_STATUS_S')
                return True
        if self.device.click_record.count(str(self.O_BOSS_MARK)) >= 3:
            self._boss_mark_flag = True
            logger.info('Boss mark skipped due to maybe no boss')
            self.device.stuck_record_add('BATTLE_STATUS_S')
            return False
        if self.click(self.O_BOSS_MARK, interval=1.8):
            return False
        return False

    def boss_mark_reset(self):
        self._boss_mark_flag = False


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = GeneralBattle(c, d)
    self = t
    # t.check_buff([BuffClass.EXP_50, BuffClass.GOLD_50])

    img = cv2.imread(r"E:\preset3.png")
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    self.device.image = img


    def get_unselect_color(tmp1, tmp2, tmp3, size):
        # 获取未选择分组的颜色，3组之中必定存在两个颜色相似
        # area 参数格式是（x1,y1,x2,y2）
        color_1 = get_color(self.device.image,
                            (tmp1.roi_back[0], tmp1.roi_back[1],
                             tmp1.roi_back[0] + size[0], tmp1.roi_back[1] + size[1]))
        color_2 = get_color(self.device.image,
                            (tmp2.roi_back[0], tmp2.roi_back[1],
                             tmp2.roi_back[0] + size[0], tmp2.roi_back[1] + size[1]))
        color_3 = get_color(self.device.image,
                            (tmp3.roi_back[0], tmp3.roi_back[1],
                             tmp3.roi_back[0] + size[0], tmp3.roi_back[1] + size[1]))

        if color_similar(color_1, color_2):
            return color_1
        if color_similar(color_2, color_3):
            return color_2
        return color_3


    color_size = [self.C_PRESET_GROUP_1.roi_back[2],
                  self.C_PRESET_GROUP_1.roi_back[3]]
    unselected_color = get_unselect_color(self.C_PRESET_GROUP_1, self.C_PRESET_GROUP_2, self.C_PRESET_GROUP_3,
                                          size=color_size)
    color_size = [5, 5]
    unselected_color = get_unselect_color(self.C_PRESET_TEAM_1, self.C_PRESET_TEAM_2, self.C_PRESET_TEAM_3,
                                          size=color_size
                                          )


def run_task_or_default_general_battle(task) -> bool:
    """
    超时或异常时接管战斗的兜底函数
    https://github.com/runhey/OnmyojiAutoScript/issues/1884
    """
    try:
        config = task.config.general_battle_config
    except AttributeError:
        # 某些任务(如 DemonEncounter)没有直接的 general_battle_config 字段
        return False
    gb = GeneralBattle(config=task.config, device=task.device)
    return gb.run_general_battle(config=config)
