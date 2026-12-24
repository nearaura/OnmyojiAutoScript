# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
import string

from pydantic import BaseModel, Field

from tasks.Restart.config_scheduler import RestartScheduler
from tasks.Component.config_base import ConfigBase, DateTime, MultiLine


class HarvestConfig(BaseModel):
    # 默认启用
    enable: bool = Field(default=True, description='harvest_master_help')
    # 庭院事务
    enable_courtyard_affairs: bool = Field(default=True)
    # 永久勾玉卡
    enable_jade: bool = Field(default=True)
    # 签到
    enable_sign: bool = Field(default=True)
    # 999天的签到福袋
    enable_sign_999: bool = Field(default=True)
    # 邮件
    enable_mail: bool = Field(default=True)
    # 御魂加成
    enable_soul: bool = Field(default=True)
    # 体力
    enable_ap: bool = Field(default=True, description='harvest_ap_help')
    enable_guild_reward: bool = Field(default=True, title='自动领取阴阳寮礼包', description='harvest_guild_reward_help')
    enable_six_star: bool = Field(default=True, title='自动选择每日六星御魂', description='harvest_six_star_help')
    enable_orochi_ten: bool = Field(default=False, title='一键完成后挑战一次魂十',
                                   description='harvest_orochi_ten_help')
    orochi_ten_last_run_date: str = Field(default='')
    orochi_ten_switch_soul_enable: bool = Field(default=False, title='挑战魂十前切换御魂')
    orochi_ten_switch_group_team: str = Field(default='1,1', description='orochi_ten_switch_soul_help')


class TasksReset(BaseModel):
    reset_task_datetime_enable: bool = Field(default=False, description='reset_task_datetime_enable_help')
    reset_task_datetime: DateTime = Field(default="2023-01-01 00:00:00", description='rest_task_datetime_help')


class LoginCharacterConfig(BaseModel):
    # 同账号同服务器多个角色时,需要登录的角色名/服务器名
    character: str = Field(default="")


class Restart(ConfigBase):
    scheduler: RestartScheduler = Field(default_factory=RestartScheduler)
    tasks_config_reset: TasksReset = Field(default_factory=TasksReset)
    harvest_config: HarvestConfig = Field(default_factory=HarvestConfig)
    login_character_config: LoginCharacterConfig = Field(default_factory=LoginCharacterConfig)