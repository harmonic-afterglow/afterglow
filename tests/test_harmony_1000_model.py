"""The Harmony 1000 toolkit's action model: reading what a configuration does, and building
the same objects again. Checked against a real configuration when the maintainer has one
(configs/1000/): every activity and a state variable, rebuilt from their meaning with the
kit, read back the same."""
from pathlib import Path

import pytest

from afterglow.backends.harmony_1000 import config, jser, model

CONFIGS = sorted((Path(__file__).resolve().parent.parent / "configs" / "1000")
                 .glob("*/Config.EzHex"))
pytestmark = pytest.mark.skipif(not CONFIGS,
                                reason="no Harmony 1000 configuration in configs/1000")
ACTIVITY_LIST = "SelectActivity_DummyDefaultLocation"


def rebuild(kit, value, memo=None):
    """`value` built again from its meaning. An object the original shares - Logitech's
    server builds each command's send once and uses it wherever it goes - stays shared."""
    memo = {} if memo is None else memo
    if id(value) in memo:
        return memo[id(value)]
    if model.is_a(value, "action.Action"):
        found = model.action(value)
        built = kit.action(found.name, *[rebuild(kit, o, memo) for o in found.operands])
    elif model.is_a(value, "action.ActionList"):
        built = kit.action_list([rebuild(kit, a, memo) for a in model.action_list(value)])
    elif isinstance(value, jser.JObject) and value.classname == "java.lang.Integer":
        built = kit.integer(value.values()["value"])
    else:
        return value
    memo[id(value)] = built
    return built


def bindings(binding_list):
    return sorted(model.describe(model.binding(b)[0]) + " => "
                  + model.describe(model.binding(b)[1])
                  for b in model.binding_list(binding_list))


@pytest.fixture(scope="module")
def real():
    configuration = config.read(CONFIGS[0])
    context, menu = configuration.user_configuration(), configuration.menu(ACTIVITY_LIST)
    return context, menu, model.Kit.collect(context, menu)


def test_an_activity_reads_as_state_writes_and_key_bindings(real):
    _context, menu, _kit = real
    activity = next(o for o in model.walk(menu) if model.is_a(o, "base.Activity"))
    startup = model.describe(activity.external[0])
    assert "State.setValue($CurrentActivityState_0" in startup
    assert any(line.startswith("Virtual_ButtonClick_Device =>")
               for line in bindings(activity.external[3]))


def test_every_activity_rebuilt_from_its_meaning_reads_back_the_same(real):
    _context, menu, kit = real
    activities = [o for o in model.walk(menu) if model.is_a(o, "base.Activity")]
    assert activities
    for activity in activities:
        startup, leave, reenter, binding_list = activity.external[:4]
        built = kit.activity(rebuild(kit, startup), rebuild(kit, leave), rebuild(kit, reenter),
                             [kit.binding(kit.event(*model.event(model.binding(b)[0])),
                                          rebuild(kit, model.binding(b)[1]))
                              for b in model.binding_list(binding_list)])
        back = jser.read_object(jser.write_object(built))
        assert [model.describe(x) for x in back.external[:3]] == \
            [model.describe(x) for x in activity.external[:3]]
        assert bindings(back.external[3]) == bindings(binding_list)


def test_a_device_state_variable_rebuilt_is_the_same_size_and_reads_back(real):
    context, _menu, kit = real
    for variable in context.values()["m_states"].items:
        values = variable.values()
        items = [x for x in values["m_transitions"].data[0].annotation
                 if not isinstance(x, bytes)]
        # device power and input variables: their transitions are IR alone (a system
        # variable's refer to state variables, which a rebuild here would copy whole)
        if not items or any("$" in model.describe(a) for a in items[1::2]):
            continue
        memo = {}
        transitions = {tuple(int(n) for n in str(key).split("::")[1:]):
                       rebuild(kit, action, memo)
                       for key, action in zip(items[0::2], items[1::2])}
        built = kit.state_variable(str(values["m_name"]), values["m_uid"].items,
                                   values["m_minVal"], values["m_maxVal"], transitions,
                                   values["m_currentValue"], values["m_remember"])
        assert len(jser.write_object(built)) == len(jser.write_object(variable))
        back = jser.read_object(jser.write_object(built)).values()
        assert str(back["m_name"]) == str(values["m_name"])
