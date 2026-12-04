from server.core.kernel import Simulation


def test_events_execute_in_time_order():
    sim = Simulation()
    seen = []
    sim.schedule(5, lambda: seen.append("c"))
    sim.schedule(1, lambda: seen.append("a"))
    sim.schedule(3, lambda: seen.append("b"))
    sim.run()
    assert seen == ["a", "b", "c"]
    assert sim.now == 5


def test_priority_breaks_time_ties():
    sim = Simulation()
    seen = []
    sim.schedule(1, lambda: seen.append("low"), priority=0)
    sim.schedule(1, lambda: seen.append("high"), priority=10)
    sim.schedule(1, lambda: seen.append("mid"), priority=5)
    sim.run()
    assert seen == ["high", "mid", "low"]


def test_insertion_order_is_stable():
    sim = Simulation()
    seen = []
    for i in range(6):
        sim.schedule(0, lambda i=i: seen.append(i))
    sim.run()
    assert seen == list(range(6))


def test_run_until_respects_boundary_and_advances_clock():
    sim = Simulation()
    seen = []
    sim.schedule(1, lambda: seen.append(1))
    sim.schedule(3, lambda: seen.append(3))
    sim.run(until=2)
    assert seen == [1]
    assert sim.now == 2
    sim.run()
    assert seen == [1, 3]


def test_cancel_and_tags():
    sim = Simulation()
    seen = []
    event = sim.schedule(1, lambda: seen.append("cancelled"))
    sim.cancel(event)
    sim.schedule(1, lambda: seen.append("kept"), tag="work")
    sim.run()
    assert seen == ["kept"]
    assert sim.processed_by_tag == {"work": 1}
