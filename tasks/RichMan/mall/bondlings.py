# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import time
import re
import cv2

from module.logger import logger
from module.atom.image import RuleImage
from module.atom.ocr import RuleOcr

from tasks.GameUi.page import page_main, page_guild, page_mall
from tasks.RichMan.mall.navbar import MallNavbar
from tasks.Component.Buy.buy import Buy
from tasks.RichMan.assets import RichManAssets
from tasks.RichMan.config import Bondlings as BondlingsConfig


CONTRACT_STORE_SLOTS = (
    {
        'index': 1,
        'title_roi': (96, 405, 180, 42),
        'status_roi': (88, 180, 38, 144),
        'count_roi': (90, 281, 31, 34),
        'button_roi': (197, 476, 90, 38),
    },
    {
        'index': 2,
        'title_roi': (383, 405, 180, 42),
        'status_roi': (350, 180, 38, 144),
        'count_roi': (357, 284, 29, 34),
        'button_roi': (493, 472, 89, 42),
    },
    {
        'index': 3,
        'title_roi': (660, 405, 180, 42),
        'status_roi': (635, 180, 38, 144),
        'count_roi': (642, 284, 29, 31),
        'button_roi': (779, 473, 89, 42),
    },
    {
        'index': 4,
        'title_roi': (940, 405, 180, 42),
        'status_roi': (908, 180, 38, 144),
        'count_roi': (918, 285, 28, 27),
        'button_roi': (1079, 476, 93, 40),
    },
)

SOLD_OUT_TAG_TEMPLATES = (
    ('./tasks/RichMan/mall/bondlings/bondlings_sold_out.png', (23, 101), '已售罄标记'),
)


class Bondlings(Buy, MallNavbar):

    def execute_bondlings(self, con: BondlingsConfig = None):
        if not con:
            con = self.config.rich_man.bondlings
        if not con.enable:
            logger.info('Bondlings is disable')
            return
        self._enter_bondlings()

        # 商品售罄后可能会移动到末尾。每次购买前重新识别四格商品和各自状态。
        self._buy_store_item('stone', con.bondling_stone, self.I_BL_BUY_STONE, 10, 30)
        self._buy_store_item('souls', con.random_soul, self.I_BL_BUY_SOULS, 30, 20)
        self._buy_store_item('high', con.high_bondling_discs, self.I_BL_BUY_HIGH, 10, 50)
        self._buy_store_item('medium', con.medium_bondling_discs, self.I_BL_BUY_MEDIUM, 25, 20)

    def buy_contract_store_items(
        self,
        soul_quantity: int = 100,
        stone_quantity: int = 10,
    ) -> tuple[int | None, int | None, int | None, int | None]:
        """Buy random souls and bondling stones using the RichMan store logic."""
        self.goto_page(page_mall, confirm_wait=2.5)
        self._enter_bondlings()
        inventory_before = self.inspect_contract_store()
        souls_before = self.store_item_quantity(inventory_before, 'souls')
        stones_before = self.store_item_quantity(inventory_before, 'stone')
        self._buy_store_item('souls', soul_quantity, self.I_BL_BUY_SOULS, 30, 20)
        self._buy_store_item('stone', stone_quantity, self.I_BL_BUY_STONE, 10, 30)
        time.sleep(0.8)
        inventory_after = self.inspect_contract_store()
        souls_after = self.store_item_quantity(inventory_after, 'souls')
        stones_after = self.store_item_quantity(inventory_after, 'stone')
        return (
            souls_before,
            souls_after,
            stones_before,
            stones_after,
        )

    def inspect_contract_store(self) -> dict[str, dict]:
        """Read all four store cards, checking the stone card first."""
        self.screenshot()
        image = self.device.image
        item_by_index = {}

        # 商品售罄后会移动位置，因此每一格都根据商品名称重新绑定状态。
        # 当前截图中鸣契石在第 4 格，优先检查该格，再检查其余格子。
        for index in (4, 1, 2, 3):
            slot = next(slot for slot in CONTRACT_STORE_SLOTS if slot['index'] == index)
            title_candidates = self._read_store_text_candidates(image, slot['title_roi'], f'bl_store_title_{index}')
            title = next(
                (candidate for candidate in title_candidates if self._identify_contract_store_item(candidate)),
                title_candidates[0] if title_candidates else '',
            )

            x, y, width, height = slot['count_roi']
            count_rule = RuleOcr(
                name=f'bl_store_count_{index}', mode='Digit', method='Default',
                roi=(x, y, width, height), area=(x, y, width, height), keyword='',
            )
            count_ocr = count_rule.ocr(image)
            sold_out_source = None
            template_scores = []
            if isinstance(count_ocr, int) and count_ocr > 0:
                quantity = count_ocr
                sold_out = False
            else:
                logger.info(
                    f'契忆商店第 {index} 格数字未读到有效次数（{count_ocr}），先匹配售罄图片'
                )
                sold_out_source, template_scores = self._match_store_sold_out_tag(image, slot['status_roi'])
                sold_out = sold_out_source is not None
                status_candidates = []
                if not sold_out:
                    best_score = max((score for _, score in template_scores), default=-1.0)
                    template_score_text = '，'.join(
                        f'{label}={score:.3f}' for label, score in template_scores
                    )
                    logger.info(
                        f'契忆商店第 {index} 格售罄图片未命中，最高匹配度 {best_score:.3f}，'
                        f'阈值 0.700，模板分数：{template_score_text}，再用状态文字 OCR 兜底'
                    )
                    status_candidates = self._read_store_text_candidates(
                        image, slot['status_roi'], f'bl_store_status_{index}'
                    )
                    status_text_match = next(
                        (candidate for candidate in status_candidates if self._is_sold_out_text(candidate)),
                        None,
                    )
                    if status_text_match:
                        sold_out = True
                        sold_out_source = f'状态文字OCR：{status_text_match}'
                        logger.info(
                            f'契忆商店第 {index} 格图片未匹配，状态文字 OCR 兜底确认售罄：{status_text_match}'
                        )
                quantity = 0 if sold_out else None
            if sold_out:
                stock_status = '已售罄'
            elif quantity is not None:
                stock_status = f'有库存，剩余 {quantity} 次'
            else:
                stock_status = '次数未识别，库存状态未确认'

            item_key = self._identify_contract_store_item(title)
            item_by_index[index] = {
                'index': index,
                'title': title,
                'item_key': item_key,
                'status_text': sold_out_source or '',
                'count_ocr': count_ocr,
                'quantity': quantity,
                'confirmed': sold_out or quantity is not None,
                **slot,
            }
            title_log = {
                'stone': '鸣契石',
                'souls': '随机御魂',
                'high': '万象式盘',
                'medium': '千咒式盘',
            }.get(item_key, title or '商品名称未识别')
            logger.info(f'契忆商店第 {index} 格：{title_log}，{stock_status}')
            if len(title_candidates) > 1:
                logger.debug(
                    f'契忆商店第 {index} 格 OCR候选：商品={title_candidates}'
                )
            if not item_key or not (sold_out or quantity is not None):
                logger.warning(
                    f'契忆商店第 {index} 格识别未确认：商品候选={title_candidates}，'
                    f'数字识别={count_ocr}，售罄图分数={template_scores}，'
                    f'状态OCR候选={status_candidates if count_ocr <= 0 else []}'
                )

        items = {}
        for item in item_by_index.values():
            if item['item_key']:
                items[item['item_key']] = item
        if 'stone' not in items:
            logger.warning('四个商品位中未能识别到鸣契石，跳过鸣契石库存判断和购买')
        return items

    @staticmethod
    def _read_store_text_candidates(image, roi: tuple, name: str) -> list[str]:
        """Read a store label at native size and enlarged size to recover small glyphs."""
        x, y, width, height = roi
        crop = image[y:y + height, x:x + width]
        candidates = []
        for scale in (1, 2, 3):
            sample = crop if scale == 1 else cv2.resize(
                crop, (width * scale, height * scale), interpolation=cv2.INTER_CUBIC
            )
            sample_height, sample_width = sample.shape[:2]
            rule = RuleOcr(
                name=f'{name}_{scale}x', mode='Single', method='Default',
                roi=(0, 0, sample_width, sample_height),
                area=(0, 0, sample_width, sample_height), keyword='',
            )
            rule.score = 0.45
            text = rule.ocr(sample) or ''
            text = ''.join(text.split())
            if text and text not in candidates:
                candidates.append(text)
        return candidates

    @staticmethod
    def _match_store_sold_out_tag(image, status_roi: tuple) -> tuple[str | None, list[tuple[str, float]]]:
        scores = []
        for template_path, template_size, label in SOLD_OUT_TAG_TEMPLATES:
            template = RuleImage(
                roi_front=(0, 0, *template_size),
                roi_back=status_roi,
                method='Template matching',
                threshold=1.01,
                file=template_path,
            )
            template.match(image)
            scores.append((label, template.last_score))
        best_label, best_score = max(scores, key=lambda item: item[1])
        if best_score >= 0.70:
            logger.info(f'契忆商店命中售罄图片：匹配度 {best_score:.3f}，模板={best_label}')
            return best_label, scores
        return None, scores

    @staticmethod
    def _is_sold_out_text(text: str) -> bool:
        # PaddleOCR 可能把“售罄”识别成“售馨”或“售楼”。
        return any(token in text for token in ('售罄', '售馨', '售楼'))

    @staticmethod
    def _identify_contract_store_item(title: str) -> str | None:
        if '鸣契石' in title or '契石' in title or '鸡熟石' in title:
            return 'stone'
        if '随机御魂' in title or '御魂' in title:
            return 'souls'
        if '万象式盘' in title or '万象' in title:
            return 'high'
        if '千咒式盘' in title or '千咒' in title or ('千' in title and '式盘' in title):
            return 'medium'
        return None

    @staticmethod
    def store_item_quantity(inventory: dict[str, dict], item_key: str) -> int | None:
        item = inventory.get(item_key)
        if not item or not item['confirmed']:
            return None
        return item['quantity']

    def _buy_store_item(
        self,
        item_key: str,
        buy_number: int,
        template: RuleImage,
        buy_max: int,
        buy_money: int,
    ) -> None:
        inventory = self.inspect_contract_store()
        item = inventory.get(item_key)
        if not item:
            logger.warning(f'未定位到契忆商店商品 {item_key}，跳过购买')
            return
        if not item['confirmed'] or item['quantity'] is None:
            logger.warning(f'{item["title"] or item_key}库存状态未确认，跳过购买')
            return
        if item['quantity'] <= 0:
            logger.info(f'{item["title"] or item_key}已售罄或剩余次数为 0，跳过购买')
            return
        button_roi = item['button_roi']
        button = RuleImage(
            roi_front=button_roi,
            roi_back=button_roi,
            method=template.method,
            threshold=template.threshold,
            file=template.file,
        )
        self._bondlings_base(
            buy_button=button,
            remain_number=None,
            check_class=1 if item_key == 'souls' else 2,
            buy_number=min(buy_number, item['quantity']),
            buy_max=buy_max,
            buy_money=buy_money,
            confirmed_remain=item['quantity'],
        )

    def _bondlings_base(self, buy_button: RuleImage, remain_number: RuleOcr | None, check_class: int,
                       buy_number: int, buy_max: int, buy_money: int, confirmed_remain: int | None = None):
        """

        :param buy_button: 对应的兑换按钮
        :param remain_number: 对应的检查剩余数量的ocr
        :param check_money: 对应的检查剩余金钱的第一个
        :param buy_number: 购买多少
        :param buy_max: 这一个种类一次性最多购买多少
        :param buy_money: 每一个购买的钱数
        :return:
        """
        logger.hr(buy_button.name, 3)
        if buy_number == 0:
            logger.info('Buy number is 0')
            return
        self.screenshot()

        # if buy_button.name == 'BONDLINGS_BL_BUY_SOULS':
        #     if self.appear(self.I_ME_SOULS_NEW):
        #         # 契灵御魂已经买光
        #         logger.warning('本周契灵御魂已经买光')
        #         return
        # pos = self.O_BL_RES_SOULS_new.ocr_full(self.device.image)

        # 检查是否出现了购买按钮
        if not self.appear(buy_button):
            logger.warning('Buy button is not appear')
            return
        # 检查剩余数量
        _remain = confirmed_remain if confirmed_remain is not None else remain_number.ocr(self.device.image)
        if _remain == 0:
            logger.warning('商品已售罄或本周剩余次数为 0')
            return
        if _remain < buy_number:
            logger.warning(f'Remain number is {_remain}, buy number is {buy_number}')
            buy_number = _remain
        # 检查金钱
        cu, re, total = self.O_BL_CHECK_MONEY.ocr(self.device.image)
        if cu + re != total:
            logger.warning('Check money is error')
            logger.warning(f'cu: {cu}, re: {re}, total: {total}')
            return
        money_enough = cu >= buy_money * buy_number
        if not money_enough:
            logger.warning(f'Money is not enough {cu}')
            buy_number = cu // buy_money
            if buy_number <= 0:
                logger.warning('Money is not enough for one item')
                return
        # 购买
        logger.info(f'Buy number is {buy_number}')
        if buy_number >= buy_max:
            buy_cycles_number = buy_number // buy_max
            buy_res_number = buy_number % buy_max
        else:
            buy_cycles_number = None
            buy_res_number = buy_number

        if buy_cycles_number:
            for i in range(buy_cycles_number):
                self.buy_more(buy_button)
                time.sleep(0.5)
        if buy_res_number:
            self.buy_more(buy_button, buy_res_number)
            time.sleep(0.5)





if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device

    c = Config('oas1')
    d = Device(c)
    t = Bondlings(c, d)

    t.execute_bondlings()


