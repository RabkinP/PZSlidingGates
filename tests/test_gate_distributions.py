"""Fallback motor loot: added once to GarageTools and CrateTools at weight 0.8 (requires lupa)."""
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'mod/SlidingGates/42/media/lua/server/Items/SG_Distributions.lua'

lua = LuaRuntime()
lua.execute(r'''
function require() end
ProceduralDistributions = { list = {
  GarageTools = { rolls = 4, items = { "Hammer", 8 } },
  CrateTools = { rolls = 4, items = {} },
  GarageMechanics = { rolls = 4, items = {} },
} }
''')
lua.execute(SRC.read_text())

def pairs_of(name):
    items = lua.eval(f'ProceduralDistributions.list.{name}.items')
    seq = [items[i] for i in range(1, len(items) + 1)]
    return list(zip(seq[::2], seq[1::2]))

for name in ('GarageTools', 'CrateTools'):
    motors = [w for k, w in pairs_of(name) if k == 'SlidingGates.ElectricMotor']
    assert motors == [0.8], (name, motors)
assert pairs_of('GarageTools')[0] == ('Hammer', 8)
assert pairs_of('GarageMechanics') == []

scripts = (ROOT / 'mod/SlidingGates/42/media/scripts/SG_drive.txt').read_text()
assert 'module SlidingGates' in scripts and 'item ElectricMotor' in scripts
print('distribution checks passed')
