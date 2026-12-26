"""Exercise activity ticket checks without a game device or an OCR server."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.exception import TaskEnd
from module.ocr.sub_ocr import DigitCounter
from tasks.ActivityShikigami.script_task import ScriptTask as Activity
from tasks.BudokaiTournament.script_task import ScriptTask as Tournament


class ActivityTicketTests(unittest.TestCase):
    def make_task(self, kind, mode):
        task = kind.__new__(kind)
        task.conf = SimpleNamespace(
            general_climb=SimpleNamespace(run_sequence_v=[mode], limit_time_v=None),
            run_sequence=lambda: [mode],
            daily_training=SimpleNamespace(limit_daily_training=5),
        )
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.wait_until_appear = Mock(return_value=True)
        task.screenshot = Mock()
        task.goto_page = Mock()
        task.set_next_run = Mock()
        return task

    def mock_ocr(self, rule, *values):
        model = Mock()
        model.ocr_single_line.side_effect = [(text, 1.0) for text in values]
        context = patch.dict(rule.__dict__, model=model)
        context.start()
        self.addCleanup(context.stop)
        return model.ocr_single_line

    def test_digit_api_keeps_true_zero_and_counter_preserves_input_in_log(self):
        task = self.make_task(Activity, 'ap')
        self.mock_ocr(task.O_REMAIN_AP, '00', '000', '12')
        self.assertEqual([task.O_REMAIN_AP.ocr(task.device.image) for _ in range(3)], [0, 0, 12])
        with patch('module.ocr.sub_ocr.logger.warning') as warning:
            self.assertEqual(DigitCounter.ocr_str_digit_counter('invalid text'), (0, 0, 0))
            self.assertIn('invalid text', warning.call_args.args[0])
        self.assertEqual(DigitCounter.ocr_str_digit_counter('3/8'), (3, 5, 8))

    def test_counter_log_preserves_raw_text_before_cleanup(self):
        task = self.make_task(Activity, 'boss')
        rule = task.O_REMAIN_BOSS
        self.mock_ocr(rule, '12/XX')
        with patch('module.ocr.base_ocr.logger.warning') as warning:
            self.assertEqual(rule.ocr(task.device.image), (0, 0, 0))
            self.assertIn('12/XX', warning.call_args_list[0].args[0])
            self.assertIn(str(rule.roi), warning.call_args_list[0].args[0])

    def test_missing_button_never_reads_ticket_area(self):
        task = self.make_task(Tournament, 'daily_training')
        task.wait_until_appear.return_value = False
        read = self.mock_ocr(task.O_REMAIN_AP)
        self.assertFalse(task.check_tickets_enough())
        self.assertTrue(task.ticket_read_failed)
        self.assertEqual(task.wait_until_appear.call_count, 3)
        read.assert_not_called()

    def test_button_timeout_and_unclear_ocr_retry_until_positive(self):
        task = self.make_task(Activity, 'ap')
        task.wait_until_appear.side_effect = [False, True, True]
        read = self.mock_ocr(task.O_REMAIN_AP, '00', '900')
        self.assertTrue(task.check_tickets_enough())
        self.assertEqual(read.call_count, 2)
        self.assertFalse(task.ticket_read_failed)

    def test_zero_requires_confirmation(self):
        task = self.make_task(Tournament, 'daily_training')
        self.mock_ocr(task.O_REMAIN_AP, '0', '7', '0', '0')
        self.assertTrue(task.check_tickets_enough())
        self.assertFalse(task.check_tickets_enough())
        self.assertFalse(task.ticket_read_failed)

    def test_cultivation_drills_accepts_plain_number_or_valid_counter(self):
        task = self.make_task(Tournament, 'cultivation_drills')
        self.mock_ocr(task.O_REMAIN_BOSS, '5', '12/10', '3/10', '10/10', '10/10')
        self.assertTrue(task.check_tickets_enough())
        self.assertTrue(task.check_tickets_enough())
        self.assertFalse(task.check_tickets_enough())
        task.wait_until_appear.assert_not_called()
        self.assertEqual(task.screenshot.call_count, 5)

    def test_unconfirmed_tickets_use_failure_interval_in_both_activities(self):
        for kind, mode, name in [(Activity, 'ap', 'ActivityShikigami'),
                                 (Tournament, 'daily_training', 'BudokaiTournament')]:
            with self.subTest(task=name):
                task = self.make_task(kind, mode)
                setattr(task, f'_run_{mode}', task.check_tickets_enough)
                task.switch_next = Mock()
                self.mock_ocr(task.O_REMAIN_AP, '', '00', 'noise')
                with self.assertRaises(TaskEnd):
                    task.run()
                self.assertEqual(task.wait_until_appear.call_count, 3)
                task.set_next_run.assert_called_once_with(task=name, success=False, finish=True, server=False)
