# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import re
from abc import abstractmethod

from module.logger import logger
from module.ocr.base_ocr import OcrMode
from tasks.Component.GeneralBattle.general_battle import GeneralBattle


class BaseActivity(GeneralBattle):
    ticket_read_failed = False

    def _check_tickets(self, rule, *, wait_for_fire=True) -> bool:
        """只在连续两帧确认零余额后判定票已用完，无法确认则按失败间隔重试。"""
        zero_seen = False
        for _ in range(3):
            if wait_for_fire:
                # wait_until_appear 已截图，沿用确认挑战按钮的这一帧。
                if not self.wait_until_appear(self.O_FIRE, wait_time=3):
                    zero_seen = False
                    continue
            else:
                self.screenshot()

            text = rule.ocr_single_line(self.device.image, raw=True).strip()
            remaining = None
            # 多个零可能来自被截断的数量，例如 900 识别成 00。
            if text.isdecimal() and (text == '0' or int(text) > 0):
                remaining = int(text)
            elif rule.mode == OcrMode.DIGITCOUNTER:
                match = re.fullmatch(r'(\d+)/(\d+)', text)
                if match:
                    used, total = map(int, match.groups())
                    if total > 0 and used <= total:
                        remaining = total - used

            if remaining is None:
                logger.warning(f'[{rule.name}] Unclear ticket count at {rule.roi}: {text!r}')
                zero_seen = False
                continue
            if remaining > 0:
                return True
            if zero_seen:
                logger.info(f'[{rule.name}] No tickets left')
                return False
            zero_seen = True

        logger.warning(f'[{rule.name}] Unable to confirm ticket count, rescheduling activity')
        self.ticket_read_failed = True
        return False

    @abstractmethod
    def run(self) -> None:
        pass

    @abstractmethod
    def home_main(self) -> bool:
        """
        从庭院到活动的爬塔界面
        :return:
        """
        pass

    @abstractmethod
    def main_home(self) -> bool:
        """
        从活动的爬塔界面到庭院
        :return:
        """