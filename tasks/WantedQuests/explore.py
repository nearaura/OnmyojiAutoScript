from cached_property import cached_property

from module.atom.animate import RuleAnimate
from module.atom.image import RuleImage
from module.base.timer import Timer
from module.logger import logger
from tasks.Exploration.base import BaseExploration, Scene
from tasks.Exploration.version import HighLight


class ExploreWantedBoss(Exception):
    # 出现一种情况，要求的怪是仅仅最后的Boss，其他小怪不是
    pass


class ExploreSearchExhausted(Exception):
    # 连续搜索后仍未找到高亮目标，结束当前悬赏目标
    pass


class WQExplore(BaseExploration, HighLight):
    _cnt_exploration: int = 0

    @cached_property
    def _swipe_stability(self):
        return RuleAnimate(self.I_SWIPE_END)

    def _return_to_wanted_map(self):
        timeout = Timer(15).start()
        stable = Timer(1, count=2)
        while not timeout.reached():
            self.screenshot()
            chapter = self.appear(self.I_E_EXPLORATION_CLICK) or self._chapter_menu_visible()
            if (not chapter and self.appear(self.I_CHECK_EXPLORATION)
                    and self.appear(self.I_EXPLORATION_GOTO_SOUL_ZONE)):
                if stable.start().reached():
                    logger.info('Wanted quest world map stable for 1s')
                    return
                continue
            stable.clear()
            # 两层界面都有黄色返回键，只有确认章节页时才点击。
            if chapter:
                if self.appear_then_click(self.I_UI_BACK_YELLOW, interval=3):
                    logger.info('Leaving chapter menu for wanted quest map')
        raise RuntimeError('Wanted quest world map not stable within 15s')

    def _chapter_menu_visible(self, items=None):
        if items is None:
            items = self.O_WQ_TEXT_ALL.detect_and_ocr(self.device.image)
        return any(item.ocr_text.strip() in ('探索', '普通', '困难', '挑战')
                   for item in items)

    def explore(self, goto: RuleImage, num: int):
        logger.info(f'Start exploring with number: {num}')
        explore_init = False
        explore_only_boss: bool = True
        _cnt_exploration = 0
        search_fail_cnt = 0
        search_fail_timer = Timer(3.2)  # 这里设置的时间一定要大于S_SWIPE_BACKGROUND_RIGHT滑动的时间
        # https://github.com/runhey/OnmyojiAutoScript/pull/1697 云景阆苑 皮肤
        from tasks.Component.Costume.config import MainType
        if self.config.model.global_game.costume_config.costume_main_type == MainType.COSTUME_MAIN_13:
            self.TEMPLATE_GIF.match = self.TEMPLATE_GIF.match_with_multi_scale
            logger.info("Costume '云景阆苑' detected, enable multi-scale matching for highlight")
        else:
            self.TEMPLATE_GIF.match = self.TEMPLATE_GIF.match_origin
        while 1:
            self.screenshot()
            if self.appear(self.I_UI_BACK_YELLOW) and self.appear(self.I_E_EXPLORATION_CLICK):
                break
            if self.appear_then_click(goto, interval=2):
                continue

        while 1:
            scene = self.get_current_scene(reuse_screenshot=False)
            # 进入探索
            if scene == Scene.ENTRANCE:
                if _cnt_exploration >= num:
                    logger.info('Execution exploration end')
                    # --退出到探索大世界--
                    self._return_to_wanted_map()
                    if explore_only_boss:
                        raise ExploreWantedBoss
                    break
                self.ui_click(self.I_E_EXPLORATION_CLICK, stop=self.I_E_SETTINGS_BUTTON)
                continue
            # 探索大世界
            elif scene == Scene.WORLD:
                self.wait_until_stable(
                    self.I_CHECK_EXPLORATION,
                    timer=Timer(limit=0.5, count=2),
                    timeout=Timer(2, count=10)
                )
                curr_scene = self.get_current_scene(reuse_screenshot=False)
                if curr_scene == Scene.WORLD and _cnt_exploration >= num:
                    logger.info('All Done')
                    break
                continue
            # 探索里面
            elif scene == Scene.MAIN:
                # if not explore_init:
                #     count = 0
                #     while count < 5:
                #         if self.appear(self.I_E_AUTO_ROTATE_ON):
                #             break
                #         if self.appear(self.I_E_AUTO_ROTATE_OFF, interval=1.5):
                #             self.click(self.I_E_AUTO_ROTATE_OFF)
                #             count += 1
                #     explore_init = True
                #     continue
                # 小纸人
                if self.appear(self.I_BATTLE_REWARD):
                    if self.ui_get_reward(self.I_BATTLE_REWARD):
                        continue
                # boss
                if self.appear(self.I_BOSS_BATTLE_BUTTON):
                    if self.fire(self.I_BOSS_BATTLE_BUTTON):
                        logger.info(f'Boss battle, minions cnt {self.minions_cnt}')
                        _cnt_exploration += 1
                        search_fail_cnt = 0
                        explore_only_boss = False
                    continue
                # 小怪
                if self.appear(self.TEMPLATE_GIF) and self.fire(self.TEMPLATE_GIF):
                    search_fail_cnt = 0
                    explore_only_boss = False
                    logger.info(f'Fight, minions cnt {self.minions_cnt}')
                    continue
                # 向后拉,寻找怪
                if search_fail_timer.reached():
                    # 最后一次滑动也回到主循环，给闪光完整的匹配时间。
                    if search_fail_cnt < 3:
                        self._swipe_stability.refresh()
                        self.swipe(self.S_SWIPE_BACKGROUND_RIGHT)
                        search_fail_cnt += 1
                        logger.info(f'Wanted quest exploration swipe {search_fail_cnt}/3')
                        self.wait_animate_stable(self._swipe_stability, timeout=3)
                        search_fail_timer.reset()
                        continue

                    logger.info('No highlighted monster after three swipes, leaving exploration')
                    self.quit_explore()
                    self._return_to_wanted_map()
                    raise ExploreSearchExhausted
                if not search_fail_timer.started():
                    search_fail_timer.start()
            elif scene == Scene.BATTLE_PREPARE:
                self.ui_click_until_disappear(self.I_PREPARE_HIGHLIGHT, interval=0.5)
            elif scene == Scene.UNKNOWN:
                continue


if __name__ == '__main__':
    from module.config.config import Config
    from module.device.device import Device
    from tasks.WantedQuests.assets import WantedQuestsAssets

    config = Config('oas1')
    device = Device(config)
    t = WQExplore(config, device)
    t.explore(goto=WantedQuestsAssets.I_GOTO_1, num=2)
