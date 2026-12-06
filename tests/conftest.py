from unittest.mock import patch


def pytest_addoption(parser):
    parser.addoption("--mvp-plugins", choices=("all-on", "all-off"), default=None)


def pytest_configure(config):
    mode = config.getoption("--mvp-plugins")
    if mode is None:
        return

    from rp_engine import api, world
    from rp_engine.plugins import ALL_PLUGIN_MODULES

    initial_state = world.initial_state
    enabled = mode == "all-on"

    def configured_state(*args, **kwargs):
        state = initial_state(*args, **kwargs)
        state["plugins"] = {"enabled": enabled, "modules": dict.fromkeys(ALL_PLUGIN_MODULES, enabled)}
        return state

    # Apply before collection so API entry points and directly imported fixtures agree.
    for module in (world, api):
        override = patch.object(module, "initial_state", configured_state)
        override.start()
        config.add_cleanup(override.stop)
