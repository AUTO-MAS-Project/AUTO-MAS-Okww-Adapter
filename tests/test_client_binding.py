import pytest
from auto_mas_core import GameEntry
from auto_mas_core.host.config import RefField

from okww_adapter.client_binding import AccountClientBinding, ClientBinding


@pytest.mark.asyncio
async def test_client_options_and_account_inheritance():
    client = GameEntry.build(payload={"info": {"type": "client"}})
    emulator = GameEntry.build(payload={"info": {"type": "emulator"}})
    await client.activate()
    await emulator.activate()
    for binding in (ClientBinding, AccountClientBinding):
        spec = next(
            item
            for item in binding.model_fields["game_id"].metadata
            if isinstance(item, RefField)
        )
        assert spec.accepts(client)
        assert not spec.accepts(emulator)
        assert spec.default == "-"
        assert ("@parent" in spec.allow_values) == (binding is AccountClientBinding)
        assert spec.on_delete_callback is not None


@pytest.mark.asyncio
async def test_missing_device_never_closes_game():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from okww_adapter.AutoProxy import AutoProxyTask
    from okww_adapter.expander import OkwwExpander

    worker = SimpleNamespace(
        device=None,
        user_info=object(),
        _kill_okww_process=AsyncMock(return_value=True),
        _game_management_enabled=lambda: True,
        _kill_game_process=AsyncMock(),
    )
    await AutoProxyTask._confirm_stopped(worker)
    worker._kill_game_process.assert_not_awaited()
    expander = SimpleNamespace(
        script_config=SimpleNamespace(Game=SimpleNamespace(Enabled=True)),
        record_user_state=AsyncMock(),
    )
    await OkwwExpander._run_proxy(expander, worker)
    worker.participants = [worker.user_info, object()]
    await OkwwExpander._run_proxy(expander, worker)
    assert expander.record_user_state.await_count == 3
