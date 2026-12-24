# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import time

from module.logger import logger

from tasks.RichMan.config import MedalRoom
from tasks.RichMan.mall.friendship_points import FriendshipPoints


class Medal(FriendshipPoints):

    def execute_medal(self, con: MedalRoom = None):
        if not con:
            con = self.config.rich_man.medal_room
        if not con.enable:
            logger.info('Medal is not enable')
            return
        self._enter_medal()

        # 单件商品需要核对购买弹窗；多件商品沿用各自的限购数量和单价。
        items = [
            ('black_daruma', self.I_ME_BLACK, self.I_ME_CHECK_BLACK, 480, 1, 1, True),
            ('mystery_amulet', self.I_ME_BLUE, self.I_ME_CHECK_BLUE, 180, 1, 1, True),
            ('ap_100', self.I_ME_AP, self.I_ME_CHECK_AP, 120, 1, 1, True),
            ('random_soul', self.I_ME_SOULS, self.I_ME_CHECK_SOULS, 320, 1, 1, True),
            ('white_daruma', self.I_ME_WHITE, None, 100, 2, 2, True),
            ('challenge_pass', self.I_ME_CHALLENGE_PASS, None, 30, con.challenge_pass, 10, True),
            ('red_daruma', self.I_ME_RED, None, 30, con.red_daruma, 99, False),
            ('broken_amulet', self.I_ME_BROKEN, None, 20, con.broken_amulet, 99, False),
        ]
        pending = [item for item in items if getattr(con, item[0])]
        for scan in range(2):
            missing = []
            for item in pending:
                _, button, check, price, quantity, batch, limited = item
                if not self._find_medal_item(button, limited):
                    missing.append(item)
                    continue

                # 一旦进入购买流程，即使结果未知也不再补单。
                if check is not None:
                    self.buy_mall_one(buy_button=button, buy_check=check,
                                      money_ocr=self.O_MALL_RESOURCE_3, buy_money=price,
                                      use_current_frame=True)
                else:
                    money = self.I_MALL_RESOURCE_MEDAL.build_mall_resource_ocr(self.device.image)
                    self.buy_mall_more(buy_button=button, remain_number=limited, money_ocr=money,
                                       buy_number=quantity, buy_max=batch, buy_money=price,
                                       use_current_frame=True)
                # 购买后已售商品移到末尾，等重新排列完成再识别下一件。
                time.sleep(0.8)
            if not missing:
                break
            names = ', '.join(item[0] for item in missing)
            if scan == 0:
                logger.info(f'Medal: recheck unrecognized items: {names}')
                pending = missing
            else:
                logger.warning(f'Medal: unavailable or unrecognized after recheck: {names}')
        time.sleep(1)

    def _find_medal_item(self, button, limited: bool) -> bool:
        # 只看目标商品自身的剩余次数，其他商品的售罄标记不能证明它已售罄。
        for attempt in range(4):
            if attempt:
                time.sleep(0.5)
            self.screenshot()
            if not self.appear(self.I_SIDE_CHECK_MEDAL) or not self.appear(button):
                continue
            if not limited or self._special_check_remain(button) > 0:
                return True
        return False


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = Medal(c, d)

    t.execute_medal()

