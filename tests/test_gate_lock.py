"""Gate locks are read-only: any opening carrier with a vanilla lock sign refuses opening on
every path; nothing is written to carriers; pocket blockers are ignored (requires lupa)."""
import ast
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT/'tests/test_gate_widths.py').read_text())
MOCK = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == 'MOCK' for t in n.targets))

for width in (2, 4, 6):
    lua = LuaRuntime()
    lua.globals().package.path = str(ROOT/'mod/SlidingGates/42/media/lua/shared/?.lua').replace('\\', '/') + ';' + lua.globals().package.path
    lua.execute(MOCK)
    lua.execute(r'''
    function getText(key) return key end
    local base=IsoThumpable.new
    IsoThumpable.new=function(...)
      local o=base(...)
      o.byKey=false
      function o:isLockedByKey() return self.byKey end
      function o:isLocked() return self.locked==true end
      return o
    end
    ''')
    lua.execute((ROOT/'mod/SlidingGates/42/media/lua/client/SG_Gate.lua').read_text(encoding='utf-8'))
    lua.globals().width = width
    lua.execute(r'''
    local kind=width==2 and 'chainlink' or 'chainlink'..width
    local id=SGGate.build(square(30,20,0),kind,5)
    local leaf=partsWithRole(id,'leaf')[1]
    local far=partsWithRole(id,'slave')[width]
    local near=partsWithRole(id,'slave')[1]
    local function finish() delta=1; for _=1,width+1 do if tick then tick() end end; leaf.animating=false; if tick then tick() end end
    local function snapshot()
      local t={}
      for _,o in ipairs(SGGate.parts(id)) do t[#t+1]=tostring(o.byKey)..tostring(o.md.CustomLock) end
      return table.concat(t,',')
    end
    assert(not SGGateLock.isLocked(id)) -- a fresh vanilla gate is never locked

    -- Each vanilla sign on any opening carrier locks the gate on every path.
    local signs={
      function(o,v) o.byKey=v end,
      function(o,v) o.locked=v end,
      function(o,v) o.isLockedByPadlock=v and function() return true end or nil end,
      function(o,v) o.md.CustomLock=v or nil end,
    }
    for _,set in ipairs(signs) do
      set(far,true)
      local before=snapshot()
      assert(SGGateLock.isLocked(id))
      local ok,reason=SGGate.toggle(id); assert(ok==false and reason=='locked')
      ok,reason=SGGate.toggle(id,nil,true); assert(ok==false and reason=='locked') -- drive/remote
      near:ToggleDoor() -- E key on an unlocked carrier is undone
      assert(not leaf:IsOpen() and not near:IsOpen() and not SGGate.isMoving(id))
      assert(snapshot()==before) -- nothing is written to any carrier
      set(far,false)
    end
    assert(not SGGateLock.isLocked(id))
    -- Mod-specific fields alone are not vanilla signs.
    far.md.LEDLocked=true; assert(not SGGateLock.isLocked(id)); far.md.LEDLocked=nil

    assert(SGGate.toggle(id)); finish()
    assert(leaf:IsOpen() and #partsWithRole(id,'block')==width)
    -- Pocket blockers are ignored; closing follows the engine.
    partsWithRole(id,'block')[1].md.CustomLock=true
    assert(not SGGateLock.isLocked(id))
    assert(SGGate.toggle(id)); finish()
    assert(not leaf:IsOpen())
    ''')
print('lock checks passed')
