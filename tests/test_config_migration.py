"""已保存的账号和计划在插件启用、保存与重启之间保持同一身份。"""

from uuid import uuid4

import pytest
from auto_mas_core import ConfigCollection

from okww_adapter.config import OkwwConfig


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("old_game", "method"),
    [
        ({"AccountSwitch": False}, "NONE"),
        ({"AccountSwitch": True}, "MAS"),
        ({"AccountSwitch": False, "AccountSwitchMethod": "OKWW_SINGLE"}, "OKWW_SINGLE"),
    ],
)
async def test_builtin_accounts_survive_plugin_save_and_reload(old_game, method):
    script_id, first_id, second_id, hook = (uuid4() for _ in range(4))
    custom_arguments = '-t MultiAccountConfigTask --profile "Second account"'
    users = {
        "order": [
            {"uid": str(uid), "type": "OkwwUserConfig"} for uid in (first_id, second_id)
        ],
        "data": {
            str(first_id): {
                "Info": {"Name": "原生账号", "Base": "native", "IfQuickConfig": False},
                "Notify_CustomWebhooks": {
                    "order": [{"uid": str(hook), "type": "Webhook"}],
                    "data": {str(hook): {"Info": {"Name": "测试通知"}}},
                },
            },
            str(second_id): {
                "Info": {"Name": "独立账号", "Mode": "详细"},
                "Task": {
                    "IfCustomArguments": True,
                    "CustomArguments": custom_arguments,
                    "NativeConfigs": {"Character Config.json": {"future-option": 15}},
                },
                "Data": {"ProxyTimes": 2},
            },
        },
    }
    old = {
        "order": [{"uid": str(script_id), "type": "OkwwConfig"}],
        "data": {str(script_id): {"Game": old_game, "UserData": users}},
    }
    scripts = ConfigCollection.build([OkwwConfig], payload=old)
    await scripts.activate()
    script = scripts[script_id]
    assert script.Game.AccountSwitchMethod == method
    script.Game.AccountSwitchMethod = "OKWW"
    await script.commit()
    document = scripts.model_dump(context={"audience": "persist"})
    stored = document["data"][str(script_id)]
    assert "AccountSwitch" not in stored["Game"]
    assert stored["UserData"]["order"] == users["order"]
    restored = ConfigCollection.build([OkwwConfig], payload=document)
    await restored.activate()
    saved = restored[script_id]
    assert saved.Game.AccountSwitchMethod == "OKWW"
    assert list(saved.users.keys()) == [first_id, second_id]
    assert saved.users[first_id].Info.Base == "native"
    assert saved.users[first_id].Info.IfQuickConfig is False
    assert saved.users[first_id].Task.IfCustomArguments is False
    assert saved.users[first_id].Notify_CustomWebhooks[hook].Info.Name == "测试通知"
    second = saved.users[second_id]
    assert second.Info.Base == "independent" and second.Data.ProxyTimes == 2
    assert second.Task.IfCustomArguments is True
    assert second.Task.CustomArguments == custom_arguments
    assert second.Task.NativeConfigs == {"Character Config.json": {"future-option": 15}}
