"""Сеть симуляторов: маршрутизация каналов между файлами проекта."""

import pytest

from src.engine.runtime.simulator_network import (
    ChannelConnection,
    SimulatorNetwork,
    broadcast_targets,
    compute_active_connections,
)
from src.project.project import BroadcastConfig, Project, ReceiveConfig

pytestmark = pytest.mark.usefixtures("qapp")  # Simulator создаёт рендер карты (QThread)

TICK = "function onTick() end"


def make_network(project, **kwargs):
    prints, errors = [], []
    network = SimulatorNetwork(
        on_print=lambda filename, text: prints.append((filename, text)),
        on_error=lambda filename, text: errors.append((filename, text)),
        screen_width=32,
        screen_height=32,
        **kwargs,
    )
    network.load(project.files)
    return network, prints, errors


class TestBroadcastTargets:
    @pytest.mark.parametrize("targets, expected", [
        ("all", True), ("none", False), (["b.lua"], True), (["c.lua"], False), ([], False),
    ])
    def test_targets(self, targets, expected):
        assert broadcast_targets(BroadcastConfig(targets=targets), "b.lua") is expected


class TestComputeActiveConnections:
    def test_both_sides_must_agree(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        project.get_broadcast("a.lua").targets = "all"
        project.get_broadcast("a.lua").numbers = [1, 2]
        project.get_receive("b.lua").sources = ["a.lua"]
        project.get_receive("b.lua").numbers = {"a.lua": [2, 3]}  # пересечение — только 2
        assert compute_active_connections(project) == [ChannelConnection("a.lua", "b.lua", (2,), ())]

    def test_without_receiver_listening_there_is_no_connection(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        cfg = project.get_broadcast("a.lua")
        cfg.targets, cfg.numbers = "all", [1]
        assert compute_active_connections(project) == []

    def test_without_broadcast_channels_there_is_no_connection(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        project.get_receive("b.lua").sources = ["a.lua"]
        project.get_receive("b.lua").bools = {"a.lua": [1]}
        assert compute_active_connections(project) == []

    def test_target_not_in_explicit_list_is_skipped(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK, "c.lua": TICK})
        cfg = project.get_broadcast("a.lua")
        cfg.targets, cfg.bools = ["c.lua"], [5]
        for name in ("b.lua", "c.lua"):
            project.get_receive(name).sources = ["a.lua"]
            project.get_receive(name).bools = {"a.lua": [5]}
        assert compute_active_connections(project) == [ChannelConnection("a.lua", "c.lua", (), (5,))]

    def test_unknown_source_is_ignored(self):
        project = Project(name="p", files={"b.lua": TICK})
        project.get_receive("b.lua").sources = ["ghost.lua"]
        project.get_receive("b.lua").numbers = {"ghost.lua": [1]}
        assert compute_active_connections(project) == []

    def test_delays_are_sums_of_both_sides(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        sender = project.get_broadcast("a.lua")
        sender.targets, sender.numbers, sender.bools = "all", [1], [1]
        sender.numbers_delay, sender.bools_delay = 2, 3
        receiver = project.get_receive("b.lua")
        receiver.sources = ["a.lua"]
        receiver.numbers, receiver.bools = {"a.lua": [1]}, {"a.lua": [1]}
        receiver.numbers_delay, receiver.bools_delay = 10, 20
        connection = compute_active_connections(project)[0]
        assert (connection.numbers_delay, connection.bools_delay) == (12, 23)

    def test_channel_lists_are_sorted_and_deduplicated(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        sender = project.get_broadcast("a.lua")
        sender.targets, sender.numbers = "all", [3, 1, 3, 2]
        receiver = project.get_receive("b.lua")
        receiver.sources, receiver.numbers = ["a.lua"], {"a.lua": [2, 2, 1]}
        assert compute_active_connections(project)[0].numbers == (1, 2)

    def test_does_not_materialize_default_configs(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        compute_active_connections(project)
        assert project.broadcast == {} and project.receive == {}

    def test_empty_project(self):
        assert compute_active_connections(Project(name="p")) == []


class TestLoad:
    def test_one_simulator_per_file(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": "x = 1"})
        network, errors, _ = make_network(project)
        assert sorted(network.simulators) == ["a.lua", "b.lua"]
        assert all(sim.is_loaded for sim in network.simulators.values())
        assert errors == []
        assert [sim._filename for sim in network.simulators.values()] == ["a.lua", "b.lua"]

    def test_prints_and_errors_are_tagged_with_file_name(self):
        project = Project(name="p", files={"a.lua": "print('from a')", "b.lua": "error('bad b')"})
        network, prints, errors = make_network(project)
        assert prints == [("a.lua", "from a")]
        assert len(errors) == 1 and errors[0][0] == "b.lua" and errors[0][1].startswith("b.lua:1: bad b")

    def test_broken_file_does_not_block_the_others(self):
        project = Project(name="p", files={"a.lua": "function onTick() output.setNumber(1, 7) end",
                                           "b.lua": "function ("})
        network, _, errors = make_network(project)
        assert network.simulators["a.lua"].is_loaded
        assert network.simulators["b.lua"].is_loaded is False
        assert [filename for filename, _ in errors] == ["b.lua"]
        network.tick_all()
        assert network.simulators["a.lua"].tick_count == 1
        assert network.simulators["b.lua"].tick_count == 0

    def test_reload_replaces_the_whole_network(self):
        network, _, _ = make_network(Project(name="p", files={"a.lua": TICK}))
        old = network.simulators["a.lua"]
        network.load({"b.lua": TICK})
        assert sorted(network.simulators) == ["b.lua"]
        assert network.simulators["b.lua"] is not old

    def test_screen_size_is_applied_to_every_simulator(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        network, _, _ = make_network(project)
        assert all((sim.screen.width, sim.screen.height) == (32, 32) for sim in network.simulators.values())
        network.set_screen_size(64, 16)
        assert all((sim.screen.width, sim.screen.height) == (64, 16) for sim in network.simulators.values())
        network.load(project.files)  # и для следующего запуска
        assert all((sim.screen.width, sim.screen.height) == (64, 16) for sim in network.simulators.values())

    def test_enabled_libraries_reach_every_simulator(self):
        network = SimulatorNetwork(lambda f, t: None, lambda f, t: None, 32, 32, enabled_libraries=frozenset({"lib"}))
        assert network._enabled_libraries == frozenset({"lib"})

    def test_monitor_sizes_are_applied_to_every_simulator(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        network, _, _ = make_network(project, monitor_sizes=[(32, 16), (64, 48)])
        for simulator in network.simulators.values():
            assert [(screen.width, screen.height) for screen in simulator.screens] == [(32, 16), (64, 48)]
            assert (simulator.screen.width, simulator.screen.height) == (32, 16)
            # Прокси — стабильный объект, не совпадающий с самим ScreenAPI.
            assert simulator.screen is not simulator.screens[0]

    def test_set_monitor_sizes_updates_all_simulators_and_next_load(self):
        script = "function onDraw() screen.drawRectF(0, 0, 1, 1) end"
        project = Project(name="p", files={"a.lua": script, "b.lua": script})
        network, _, _ = make_network(project, monitor_sizes=[(32, 16), (64, 48)])
        network.tick_all()
        old_screens = {name: list(sim.screens) for name, sim in network.simulators.items()}
        proxies = {name: sim.screen for name, sim in network.simulators.items()}
        network.set_monitor_sizes([(32, 16), (128, 64), (16, 16)])
        for name, simulator in network.simulators.items():
            assert simulator.screen is proxies[name]
            assert simulator.screens[0] is old_screens[name][0]
            assert simulator.screens[1] is old_screens[name][1]
            assert [(screen.width, screen.height) for screen in simulator.screens] == [
                (32, 16), (128, 64), (16, 16),
            ]
            # 2-й монитор сменил размер — его команды сброшены; 1-й не менялся.
            assert simulator.screens[1].commands == []
        network.tick_all()  # tick_count == 1 → 1 % 3 == 1: рисует монитор 1
        for simulator in network.simulators.values():
            assert len(simulator.screens[0].commands) == 1
            assert len(simulator.screens[1].commands) == 1
        network.set_monitor_sizes([(48, 24)])
        assert all(
            [(screen.width, screen.height) for screen in simulator.screens] == [(48, 24)]
            for simulator in network.simulators.values()
        )
        network.load(project.files)  # и для следующего запуска
        assert all(
            [(screen.width, screen.height) for screen in simulator.screens] == [(48, 24)]
            for simulator in network.simulators.values()
        )

    def test_set_screen_size_resets_monitors_to_single_screen(self):
        project = Project(name="p", files={"a.lua": TICK, "b.lua": TICK})
        network, _, _ = make_network(project, monitor_sizes=[(32, 16), (64, 48)])
        network.set_screen_size(80, 40)
        for simulator in network.simulators.values():
            assert [(screen.width, screen.height) for screen in simulator.screens] == [(80, 40)]
            assert (simulator.screen.width, simulator.screen.height) == (80, 40)
        assert network._monitor_sizes == [(80, 40)]

    def test_monitors_are_queued_per_simulator(self):
        project = Project(name="p", files={"a.lua": "function onDraw() screen.drawRectF(0, 0, 1, 1) end"})
        network, _, _ = make_network(project, monitor_sizes=[(32, 16), (64, 48)])
        simulator = network.simulators["a.lua"]
        network.tick_all()  # монитор 0
        network.tick_all()  # монитор 1
        assert len(simulator.screens[0].commands) == 1
        assert len(simulator.screens[1].commands) == 1
        network.tick_all()  # снова монитор 0
        assert len(simulator.screens[0].commands) == 1
        assert len(simulator.screens[1].commands) == 1
        assert simulator.tick_count == 3


class TestRouting:
    def make_project(self, source, receiver_source="function onTick() end"):
        project = Project(name="p", files={"a.lua": source, "b.lua": receiver_source})
        cfg = project.get_broadcast("a.lua")
        cfg.targets, cfg.numbers, cfg.bools = "all", [1], [1]
        receiver = project.get_receive("b.lua")
        receiver.sources, receiver.numbers, receiver.bools = ["a.lua"], {"a.lua": [1]}, {"a.lua": [1]}
        return project

    def step(self, network, project):
        network.apply_routing(project)
        network.tick_all()

    def test_outputs_flow_to_the_receiver(self):
        project = self.make_project("function onTick() output.setNumber(1, 3) output.setBool(1, true) end")
        network, _, _ = make_network(project)
        self.step(network, project)
        self.step(network, project)
        assert network.simulators["b.lua"].input_bank.get_number(1) == 3
        assert network.simulators["b.lua"].input_bank.get_bool(1) is True

    def test_values_are_from_the_end_of_the_previous_tick(self):
        project = self.make_project(
            "counter = 0\nfunction onTick() counter = counter + 1 output.setNumber(1, counter) end",
            "function onTick() seen[#seen + 1] = input.getNumber(1) end\nseen = {}",
        )
        network, _, _ = make_network(project)
        for _ in range(3):
            self.step(network, project)
        # Маршрутизация идёт до тика: b на своём тике видит выход a ПРЕДЫДУЩЕГО тика.
        seen = network.simulators["b.lua"]._runtime.globals()["seen"]
        assert list(seen.values()) == [0, 1, 2]
        assert network.simulators["a.lua"].output_bank.get_number(1) == 3

    def test_receiver_sees_value_in_the_same_tick_it_is_routed(self):
        project = self.make_project("function onTick() output.setNumber(1, 9) end")
        network, _, _ = make_network(project)
        self.step(network, project)  # a: 9; b: ещё 0
        self.step(network, project)
        assert network.simulators["b.lua"].input_bank.get_number(1) == 9

    def test_cycle_between_files_needs_no_topological_order(self):
        project = Project(name="p", files={
            "a.lua": "function onTick() output.setNumber(1, (input.getNumber(1) or 0) + 1) end",
            "b.lua": "function onTick() output.setNumber(1, input.getNumber(1)) end",
        })
        project.get_broadcast("a.lua").targets = "all"
        project.get_broadcast("a.lua").numbers = [1]
        project.get_broadcast("b.lua").targets = "all"
        project.get_broadcast("b.lua").numbers = [1]
        project.get_receive("a.lua").sources = ["b.lua"]
        project.get_receive("a.lua").numbers = {"b.lua": [1]}
        project.get_receive("b.lua").sources = ["a.lua"]
        project.get_receive("b.lua").numbers = {"a.lua": [1]}
        network, _, _ = make_network(project)
        for _ in range(7):
            self.step(network, project)
        # a видит собственный выход через b — двумя тиками позже: 1,1,2,2,3,3,4.
        assert network.simulators["a.lua"].output_bank.get_number(1) == 4
        assert network.simulators["b.lua"].output_bank.get_number(1) == 3

    def test_channels_not_agreed_by_both_sides_are_untouched(self):
        project = Project(name="p", files={"a.lua": "function onTick() output.setNumber(1, 1) output.setNumber(2, 2) end",
                                           "b.lua": TICK})
        cfg = project.get_broadcast("a.lua")
        cfg.targets, cfg.numbers = "all", [1, 2]
        receiver = project.get_receive("b.lua")
        receiver.sources, receiver.numbers = ["a.lua"], {"a.lua": [2]}  # слушает только канал 2
        network, _, _ = make_network(project)
        self.step(network, project)
        self.step(network, project)  # значения доходят только со второго шага
        bank = network.simulators["b.lua"].input_bank
        assert bank.get_number(2) == 2
        assert bank.get_number(1) == 0.0
        assert bank.written_numbers == {1}  # индекс канала 2; канал 1 маршрутизация вообще не трогала

    def test_receiver_not_targeted_gets_nothing(self):
        project = Project(name="p", files={"a.lua": "function onTick() output.setNumber(1, 5) end",
                                           "b.lua": TICK, "c.lua": TICK})
        cfg = project.get_broadcast("a.lua")
        cfg.targets, cfg.numbers = ["b.lua"], [1]
        for name in ("b.lua", "c.lua"):
            project.get_receive(name).sources = ["a.lua"]
            project.get_receive(name).numbers = {"a.lua": [1]}
        network, _, _ = make_network(project)
        self.step(network, project)
        self.step(network, project)
        assert network.simulators["b.lua"].input_bank.get_number(1) == 5
        assert network.simulators["c.lua"].input_bank.get_number(1) == 0.0

    def test_source_missing_from_the_run_is_skipped(self):
        project = self.make_project("function onTick() output.setNumber(1, 5) end")
        network, _, _ = make_network(project)
        del network.simulators["a.lua"]  # b запущен, a — нет (набор файлов для запуска)
        self.step(network, project)
        assert network.simulators["b.lua"].input_bank.get_number(1) == 0.0

    @pytest.mark.parametrize("delay, expected", [(0, 4), (1, 3), (2, 2), (3, 1)])
    def test_delay_is_the_sum_of_broadcast_and_receive_delays(self, delay, expected):
        project = self.make_project(
            "counter = 0\nfunction onTick() counter = counter + 1 output.setNumber(1, counter) end"
        )
        project.get_broadcast("a.lua").numbers_delay = delay // 2
        project.get_receive("b.lua").numbers_delay = delay - delay // 2
        network, _, _ = make_network(project)
        for _ in range(5):
            self.step(network, project)
        # На маршрутизации 5-го шага история a: 0,1,2,3,4 — задержка «отматывает» её.
        assert network.simulators["b.lua"].input_bank.get_number(1) == expected

    def test_routing_does_not_create_default_configs(self):
        project = self.make_project("function onTick() end")
        network, _, _ = make_network(project)
        project.broadcast.pop("a.lua")
        project.receive.pop("b.lua")
        self.step(network, project)
        assert project.broadcast == {} and project.receive == {}
