"""Exercise the scheduler without starting a game, emulator or queue worker."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, call, patch

from module.exception import GameNotRunningError, RequestHumanTakeover, TaskEnd
from script import InstanceGuard, Script


class SchedulerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = Script('offline')
        self.scheduler.config = self.config = Mock()
        self.scheduler.device = self.device = Mock(is_desktop=False)
        self.config.script.device.run_background_only = True
        self.config.script.optimization.queue_mode = False
        self.config.script.error.error_repeated = False
        self.config.script.error.handle_error = True
        self.config.should_reload.return_value = False
        self.scheduler.exception_handler = Mock()
        logger = patch('script.logger')
        self.addCleanup(logger.stop)
        self.logger = logger.start()

    def test_repeated_game_exit_hits_failure_limit(self):
        self.device.screenshot.side_effect = GameNotRunningError('offline')
        self.scheduler.get_next_task = Mock(side_effect=['RealmRaid'] * 3)
        with patch('script.del_cached_property'), patch('script.I18n.trans_zh_cn'), self.assertRaises(SystemExit):
            self.scheduler.loop()
        self.assertEqual(self.scheduler.failure_record['RealmRaid'], 3)
        self.assertEqual(self.config.task_call.call_args_list, [call('Restart')] * 3)
        self.config.notifier.push.assert_called_once()

    def test_restart_can_run_without_a_game_window(self):
        self.device.screenshot.side_effect = GameNotRunningError('offline')
        with patch('script.load_module') as load:
            load.return_value.ScriptTask.return_value.run.side_effect = TaskEnd
            self.assertTrue(self.scheduler.run('Restart'))
        self.config.task_call.assert_not_called()

    def test_due_task_wakes_emulator_before_device_reconnect(self):
        self.scheduler._emulator_down = True
        self.scheduler.get_next_task = Mock(side_effect=['RealmRaid', StopIteration])
        self.scheduler.run = Mock(return_value=True)
        events = Mock()
        self.device.emulator_start = events.start
        with patch('script.Device', events.connect), self.assertRaises(StopIteration):
            events.connect.return_value.is_desktop = False
            self.scheduler.loop()
        self.assertEqual(events.mock_calls[:2], [call.start(), call.connect(self.config)])
        self.assertFalse(self.scheduler._emulator_down)
        self.scheduler.run.assert_called_once_with('RealmRaid')

    def test_failed_wakeup_keeps_device_down(self):
        self.scheduler._emulator_down = True
        self.device.emulator_start.return_value = False
        with patch('script.Device') as connect, self.assertRaises(RequestHumanTakeover):
            self.scheduler._wake_emulator_if_needed()
        connect.assert_not_called()
        self.assertTrue(self.scheduler._emulator_down)

    @patch('script.time.sleep')
    def test_queue_errors_do_not_grant_access(self, sleep):
        self.config.script.optimization.queue_mode = True
        guard = Mock()
        guard.try_acquire.side_effect = [OSError('locked'), True]
        with patch('script.InstanceGuard', POLL_INTERVAL=InstanceGuard.POLL_INTERVAL,
                   side_effect=[OSError('init'), guard]):
            self.assertTrue(self.scheduler._try_acquire_queue_token())
        self.assertEqual(sleep.call_args_list, [call(InstanceGuard.POLL_INTERVAL)] * 2)
        self.logger.exception.assert_called_once()
        self.device.emulator_stop.assert_not_called()

    @patch('script.time.sleep')
    def test_queue_wait_can_be_interrupted_by_config_reload(self, sleep):
        self.config.script.optimization.queue_mode = True
        self.config.should_reload.return_value = True
        self.scheduler.instance_guard = Mock()
        self.scheduler.instance_guard.try_acquire.return_value = False
        self.assertFalse(self.scheduler._try_acquire_queue_token())
        sleep.assert_called_once_with(InstanceGuard.POLL_INTERVAL)

    def test_task_due_during_queue_wait_skips_idle_actions(self):
        now = datetime.now()
        task = self.config.get_next.return_value
        task.command = 'RealmRaid'
        task.next_run = now + timedelta(seconds=1)
        self.scheduler.anti_ban_guard.wake_time = Mock(return_value=None)
        self.scheduler._handle_wait_during_idle = Mock(side_effect=AssertionError)
        with patch('script.datetime') as clock:
            clock.now.side_effect = [now, now + timedelta(seconds=3)]
            self.assertEqual(self.scheduler.get_next_task(), 'RealmRaid')

    def test_scheduler_exit_removes_queue_entry_even_on_failure(self):
        guard = self.scheduler.instance_guard = Mock()
        self.scheduler.get_next_task = Mock(side_effect=SystemExit(1))
        with self.assertRaises(SystemExit):
            self.scheduler.loop()
        guard.remove_from_queue.assert_called_once()
        self.assertIsNone(self.scheduler.instance_guard)
