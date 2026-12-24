# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import time
import re

from module.logger import logger
from module.atom.image import RuleImage

from tasks.GameUi.page import page_main, page_guild
from tasks.RichMan.mall.navbar import MallNavbar
from tasks.Component.Buy.buy import Buy
from tasks.RichMan.assets import RichManAssets
from tasks.RichMan.config import SpecialRoom


class Special(Buy, MallNavbar):

    def execute_special(self, con: SpecialRoom = None):
        if not con:
            con = self.config.rich_man.special_room
        if not con.enable:
            logger.info('Special room is not enable')
            return

        self._enter_special()
        if con.totem_pass and self._find_special_item(self.I_SP_BUY_TOTEM):
            self._special_totom(con.totem_pass)
        self._buy_discs(self.I_SP_BUY_MEDIUM, con.medium_bondling_discs)
        self._buy_discs(self.I_SP_BUY_LOW, con.low_bondling_discs)
        self.screenshot()
        if self.appear(self.I_BUY_PLUS):
            self._buy_cancel(self.I_BUY_PLUS)

    def _find_special_item(self, target: RuleImage) -> bool:
        # 领奖后可能仍停留在数量弹窗，也可能已回到货架顶部。
        self.screenshot()
        if self.appear(self.I_BUY_PLUS):
            if not self._buy_cancel(self.I_BUY_PLUS):
                return False
            time.sleep(0.5)
        for attempt in range(6):
            self.screenshot()
            if self.appear(target):
                return True
            if attempt == 5 or self.appear(self.I_SP_SWIPE_CHECK):
                break
            if not self.appear(self.I_SIDE_CHECK_SPECIAL):
                logger.warning('Special shop not visible, stop searching')
                return False
            self.swipe(self.S_SP_DOWN)
            time.sleep(2)
        logger.warning(f'Special shop: cannot find {target.name}, skip')
        return False

    def _buy_discs(self, target: RuleImage, requested: int):
        expected = None
        while requested > 0:
            if not self._find_special_item(target):
                return
            remain = self._special_check_remain(target)
            if remain <= 0 or (expected is not None and remain != expected):
                logger.warning(f'{target.name}: remaining {remain}, expected {expected}, stop buying')
                return
            # 每轮最多 20 个，尾批只买配置要求的数量。
            batch = min(requested, remain, 20)
            logger.info(f'{target.name}: buy {batch}, remaining before purchase: {remain}')
            if not self.buy_more(target, batch, exact_quantity=True, select_max=(batch == 20)):
                logger.warning(f'{target.name}: purchase not confirmed, stop buying')
                return
            expected = remain - batch
            requested = min(requested - batch, expected)
            time.sleep(0.5)

    def _special_totom(self, totem_pass: bool):
        """
        购买御灵，要求必须下滑出现御灵
        :return:
        """
        logger.hr('Buy totem', 3)
        if not totem_pass:
            logger.info('Buy totem is disabled')
            return
        # 检查剩余数量
        buy_number = 40
        remain_number = self._special_check_remain(self.I_SP_BUY_TOTEM)
        if remain_number < buy_number:
            logger.warning(f'Totem is not enough: {remain_number}')
            if remain_number <= 0:
                logger.warning('Totem remain is empty')
                return
            buy_number = remain_number
        # 用金币买的没必要再检查金币
        # 购买
        self.buy_more(self.I_SP_BUY_TOTEM)
        time.sleep(1)

    def _special_check_remain(self, target: RuleImage):
        """
        检查这个种类的剩余， 要求必须这个出现在当前的页面
        :param target:
        :return:
        """
        upper_midpoint = target.roi_front[0] + target.roi_front[2] // 2, target.roi_front[1]
        # 重设roi
        roi = self.O_SP_RES_NUMBER.roi
        self.O_SP_RES_NUMBER.roi[0] = upper_midpoint[0] - roi[2] // 2
        self.O_SP_RES_NUMBER.roi[1] = upper_midpoint[1] - roi[3]
        # logger.info(f'图片的ROI是: {target.roi_front}')
        # logger.info(f'上中点是：{upper_midpoint}')
        # logger.info(f'数字的ROI是: {self.O_SP_RES_NUMBER.roi}')
        result = self.O_SP_RES_NUMBER.ocr(self.device.image)
        if not result:
            return 0
        # https://github.com/runhey/OnmyojiAutoScript/issues/1400
        result = (result.replace('？', '2').replace('?', '2')
                  .replace(':', '：').replace('火', '次')
                  .replace('教', '数').replace('刺', '剩')
                  .replace('头', '买'))
        # 冒号可能被漏识别, 如"剩余购买次数2", 所以冒号设为可选
        matched = re.search(r'(?:剩余)?(?:购买次数|本周剩余数量)：?(\d+)', result)
        result = int(matched.group(1)) if matched else 0
        logger.info(f'Remain [{result}]')
        return result


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = Special(c, d)

    t.execute_special()

