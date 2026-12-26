"""Exercise raid ticket and reward handling without a connected device."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from module.exception import TaskEnd
from tasks.RealmRaid.script_task import ScriptTask


class RealmRaidTests(unittest.TestCase):
    def setUp(self):
        task = self.task = ScriptTask.__new__(ScriptTask)
        task.device = SimpleNamespace(image=None)
        task.screenshot = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.appear_then_click = Mock()
        task.set_next_run = Mock()
        task.O_NUMBER = Mock()
        task.O_TEXT = Mock()
        task.O_TEXT.ocr.return_value = ''

    def assert_deferred(self, action):
        with self.assertRaises(TaskEnd):
            action()
        self.task.set_next_run.assert_called_once_with(
            task='RealmRaid', success=False, finish=True, server=False)

    def test_empty_and_below_base_are_normal_stops(self):
        self.task.O_NUMBER.ocr.side_effect = [(0, 30, 30), (4, 26, 30), (5, 25, 30)]
        self.assertFalse(self.task.is_ticket())
        self.assertFalse(self.task.check_ticket(5))
        self.assertTrue(self.task.check_ticket(5))
        self.task.set_next_run.assert_not_called()

    def test_retries_invalid_counters(self):
        self.task.O_NUMBER.ocr.side_effect = [(0, 0, 0), (31, -1, 30), (7, 23, 30)]
        self.assertTrue(self.task.check_ticket())
        self.task.set_next_run.assert_not_called()

    def test_three_failed_reads_use_failure_interval(self):
        self.task.O_NUMBER.ocr.return_value = (0, 0, 0)
        self.assert_deferred(self.task.check_ticket)
        self.assertEqual(self.task.O_NUMBER.ocr.call_count, 3)

    def test_missing_raid_page_aborts_before_reading(self):
        self.task.wait_until_appear.return_value = False
        self.assert_deferred(self.task.check_ticket)
        self.task.wait_until_appear.assert_called_once_with(self.task.I_BACK_RED, wait_time=10)
        self.task.O_NUMBER.ocr.assert_not_called()

    def test_reward_clears_before_retry(self):
        self.task.O_NUMBER.ocr.side_effect = [(0, 0, 0), (3, 27, 30)]
        self.task.O_TEXT.ocr.side_effect = ['奖励', '遮挡', '3/30']
        self.assertTrue(self.task.check_ticket())
        self.task.appear_then_click.assert_called_once_with(self.task.I_SOUL_RAID, interval=1.5)

    def test_reward_times_out_even_if_button_stays_visible(self):
        self.task.O_TEXT.ocr.return_value = '遮挡'
        with patch('tasks.RealmRaid.script_task.time.monotonic', side_effect=[0, 1, 10]):
            self.assert_deferred(self.task.reward_detect_click)
        self.assertEqual(self.task.appear_then_click.call_count, 1)
