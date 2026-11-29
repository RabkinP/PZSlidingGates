"""Real Lua 5.1: periodic gate work touches only gates whose leaf is loaded, not the whole saved registry."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT/'tests/test_gate_drive.py').read_text())
prefix = tree.body[:next(i for i, n in enumerate(tree.body) if isinstance(n, ast.For))]
ns = {'__file__': str(ROOT/'tests/test_gate_drive.py')}
exec(compile(ast.Module(body=prefix, type_ignores=[]), '<loaded-fixture>', 'exec'), ns)
ns['MOCK'] = ns['MOCK'].replace('function o:setHealth(v) self.health=v end',
    'function o:setHealth(v) self.health=v end\n function o:getHealth() return self.health end\n'
    ' function o:getMaxHealth() return self.maxHealth end\n function o:invalidateRenderChunkLevel(flags) end')

lua = ns['runtime']()
lua.globals().serverMode = True
lua.execute(r'''
loaders={};ticks={};starts={}
Events.LoadGridsquare={Add=function(fn) table.insert(loaders,fn) end}
Events.OnTick={Add=function(fn) table.insert(ticks,fn) end,Remove=function() end}
Events.OnGameStart={Add=function(fn) table.insert(starts,fn) end}
now=0;function getTimestampMs() return now end
require 'SG_Gate'
require 'SG_GateDamage'
for _,fn in ipairs(starts) do fn() end
near=SGGate.build(square(30,20,0),'chainlink',5)
far=SGGate.build(square(60,20,0),'chainlink',5)
SGGate.registry()['90,20,0']={width=2} -- saved gate in a chunk nobody has loaded this session
local polled={}
local real=SGGate.updateDamage
SGGate.updateDamage=function(id) polled[id]=(polled[id] or 0)+1; return real(id) end
local function poll(at) now=at;polled={};for _,fn in ipairs(ticks) do fn() end end

poll(0)
assert(polled[near]==1 and polled[far]==1 and polled['90,20,0']==nil, 'only loaded gates are polled')
poll(1999);assert(next(polled)==nil, 'no poll before 2 s')

-- The far chunk unloads: its squares lose their objects.
local saved={}
for k=-1,5 do local s=square(60-k,20,0);saved[s]=s.objects;s.objects={} end
poll(2000);assert(polled[near]==1 and polled[far]==nil, 'an unloaded gate is no longer polled')

-- It loads again.
for s,objects in pairs(saved) do s.objects=objects;for _,fn in ipairs(loaders) do fn(s) end end
poll(6000);assert(polled[near]==1 and polled[far]==1, 'a reloaded gate is polled again')

SGGate.remove(near)
poll(8000);assert(polled[near]==nil, 'a removed gate is not polled')
''')
print('PASS damage poll every 2 s over loaded gates only; unload, reload and removal')

# Battery charging (authority, every game minute) and the client's model/snapshot loops never look up unloaded gates.
for client in (False, True):
    lua = ns['runtime']()
    lua.globals().serverMode = not client
    lua.globals().clientMode = client
    lua.execute(r'''
    minutes={};ticks={};loaders={}
    Events.EveryOneMinute={Add=function(fn) table.insert(minutes,fn) end}
    Events.OnTick={Add=function(fn) table.insert(ticks,fn) end,Remove=function() end}
    Events.LoadGridsquare={Add=function(fn) table.insert(loaders,fn) end}
    function getTimestampMs() return 0 end
    function sendClientCommand() end
    require 'SG_GateCommon'
    require 'SG_GatePower'
    function getGameTime() return {getTimeDelta=function() return 1/48 end,getWorldAgeHours=function() return 1 end} end
    if clientMode then require 'SG_GateNetwork' end
    SGGate.registry()['90,20,0']={width=2,moving=true} -- saved gate in an unloaded chunk
    looked=0
    local real=SGGate.parts
    SGGate.parts=function(id) if id=='90,20,0' then looked=looked+1 end return real(id) end
    for _,fn in ipairs(minutes) do fn() end
    for i=1,240 do for _,fn in ipairs(ticks) do fn() end end
    assert(looked==0, 'unloaded gates were looked up '..looked..' times')
    ''')
print('PASS battery minute and client model/snapshot loops skip unloaded gates')
