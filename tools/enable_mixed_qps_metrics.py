"""Add benchmark counters to the isolated runner checkout."""

from pathlib import Path


METRICS = ("move", "stop", "harvest", "attack", "damage")


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one match: {old!r}")
    return source.replace(old, new, 1)


def instrument_method(source, method, transform):
    first = source.index(f"    void {method}(")
    last = source.index("\n    }", first)
    return source[:first] + transform(source[first:last]) + source[last:]


def count(kind):
    return f"metrics::bench_{kind}.fetch_add(1, std::memory_order_relaxed);"


room = Path("GameServer/include/DungeonRoom.h")
source = replace_once(room.read_text(), "#pragma once", '#pragma once\n#include "Metrics.h"')
source = instrument_method(source, "ApplyMove", lambda text: text + "\n        " + count("move"))
source = instrument_method(source, "ApplyHarvest", lambda text: text + "\n        if (!selected.empty()) " + count("harvest"))


def instrument_stop(text):
    text = replace_once(text, "        for (auto id", "        bool applied = false;\n        for (auto id")
    text = replace_once(text, "            dirty_.insert(id);", "            dirty_.insert(id);\n            applied = true;")
    return text + "\n        if (applied) " + count("stop")


def instrument_attack(text):
    text = replace_once(
        text, "        for (auto id",
        "        const auto target = units_.find(target_entity);\n"
        "        bool applied = false;\n        for (auto id",
    )
    text = replace_once(
        text, "            dirty_.insert(id);",
        "            dirty_.insert(id);\n"
        "            if (target != units_.end() && target->second.hp > 0.0f && target->second.team != u.team) {\n"
        "                applied = true;\n"
        "            }",
    )
    return text + "\n        if (applied) " + count("attack")


source = instrument_method(source, "ApplyStop", instrument_stop)
source = instrument_method(source, "ApplyAttack", instrument_attack)
damage_update = "                target.hp = std::max(0.0f, target.hp - kAttackDamage);"
assert source.count(damage_update) == 2
source = source.replace(damage_update, damage_update + "\n                " + count("damage"))
room.write_text(source)

metrics = Path("GameServer/include/Metrics.h")
source = replace_once(
    metrics.read_text(), "namespace metrics {",
    "namespace metrics {\n"
    + "\n".join(f"inline std::atomic<std::uint64_t> bench_{kind}{{0}};" for kind in METRICS),
)
source = replace_once(
    source, "    std::string out;",
    "    std::string out;\n"
    + "\n".join(
        f'    out += "gameserver_bench_{kind} " + std::to_string(bench_{kind}.load(std::memory_order_relaxed)) + "\\n";'
        for kind in METRICS
    ),
)
metrics.write_text(source)
