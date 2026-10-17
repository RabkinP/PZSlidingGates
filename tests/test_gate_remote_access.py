"""Borrow external remotes through native container discovery and queued transfers."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / 'tests/test_gate_drive.py').read_text())
prefix = source.body[:next(i for i, node in enumerate(source.body) if isinstance(node, ast.For))]
ns = {'__file__': str(ROOT / 'tests/test_gate_drive.py')}
exec(compile(ast.Module(body=prefix, type_ignores=[]), '<drive-fixture>', 'exec'), ns)
native = Path('E:/SteamLibrary/steamapps/common/ProjectZomboid/media/lua/client/ISUI/ISInventoryPaneContextMenu.lua').read_text()
start = 'ISInventoryPaneContextMenu.getContainers = function(character)'
get_containers = start + native.split(start, 1)[1].split('ISInventoryPaneContextMenu.addFixerSubOption', 1)[0]

for server in (False, True):
    lua = ns['runtime']()
    lua.globals().serverMode = server
    lua.execute(r'''
require 'SG_GateRemote'
function getText(key) return key end
local originalInstanceof=instanceof
function instanceof(item,kind)
 return (kind=='IsoThumpable' and item and item.thumpable) or originalInstanceof(item,kind)
end
function javaList(t)
 local result=list(t)
 function result:add(value) t[#t+1]=value end
 function result:contains(value) for _,v in ipairs(t) do if v==value then return true end end return false end
 return result
end
ArrayList={new=function() return javaList({}) end}
ISInventoryPaneContextMenu={}
package.preload['ISUI/ISInventoryPaneContextMenu']=function() return true end
ISBaseTimedAction={}
function ISBaseTimedAction:derive(name)
 local class={Type=name};class.__index=class;setmetatable(class,{__index=self});return class
end
function ISBaseTimedAction:new(character) return setmetatable({character=character},self) end
function ISBaseTimedAction:perform() end
package.preload['TimedActions/ISBaseTimedAction']=function() return true end
-- Model only the vanilla transfer's ownership/capacity contract, never direct
-- transfers in mod code. Each action is advanced explicitly to test races.
ISInventoryTransferAction={}
function ISInventoryTransferAction:new(character,item,source,destination)
 local action={character=character,item=item,source=source,destination=destination}
 function action:isValid()
  return self.item:getContainer()==self.source and not self.destination.full
 end
 function action:setOnComplete(fn) self.onCompleteFunc=fn end
 function action:complete()
  if not self:isValid() then return false end
  self.source:Remove(self.item);self.destination:AddItem(self.item);return true
 end
 return action
end
package.preload['TimedActions/ISInventoryTransferAction']=function() return true end
queue={}
ISTimedActionQueue={add=function(action) queue[#queue+1]=action end,
 getTimedActionQueue=function() return {queue=queue} end}
package.preload['TimedActions/ISTimedActionQueue']=function() return true end
Events.OnPlayerUpdate={Add=function(fn) update=fn end}
luautils={walkToContainer=function() return true end}
sent={}
function sendServerCommand(player,module,command,args) sent[#sent+1]=args end
''')
    lua.execute(get_containers)
    lua.execute(r'''
require 'SG_GateRemoteAccess'
id=SGGate.build(square(30,20,0),'chainlink')
drive=SGGate.installDrive(id,{});drive:getSquare().electricity=true
leaf=SGGate.findRole(id,'leaf');p=character(drive:getSquare())
function p:getPlayerNum() return 0 end
-- The feature must never equip, unequip, or replace the player's hand items.
function p:setPrimaryHandItem() error('primary hand changed') end
function p:setSecondaryHandItem() error('secondary hand changed') end
function getSpecificPlayer() return p end
local loot={}
function getPlayerInventory() return {inventoryPane={inventoryPage={backpacks={}}}} end
function getPlayerLoot() return {inventoryPane={inventoryPage={backpacks=loot}}} end
local function external()
 local c=container();c.parent={thumpable=true}
 function c.parent:isLockedToCharacter() return self.locked end
 function c:getParent() return self.parent end
 return c
end
glovebox=external();floor=external();hidden=external()
loot[1]={inventory=glovebox};loot[2]={inventory=floor}
remote=add(p.inv,SGGateRemote.itemType)
assert(SGGateRemote.pair(p,id,leaf.md.sgInstance,remote.id,drive.md.sgDriveIdentity))
p.inv:Remove(remote);glovebox:AddItem(remote)
local function settle()
 leaf.animating=false
 for i=1,400 do if tick then tick() end end
end
local function finish()
 while #queue>0 do
  local action=table.remove(queue,1)
  assert(action:isValid())
  if action.start then action:start() end
  assert(action:complete())
  if action.perform then action:perform() end
 end
 update(p)
end
keyBinding={};Keyboard={KEY_F9=67};package.preload['keyBinding']=function() return true end
local core={isDoingTextEntry=function() return false end,isKey=function(_,_,key) return key==67 end}
function getCore() return core end
function isGamePaused() return false end
Events.OnKeyPressed={Add=function(fn) pressed=fn end}
require 'SG_GateRemoteKey'
-- An external remote is discoverable, but is NEVER owned on the authority.
assert(SGGateRemote.nearest(p)==id)
assert(not SGGateRemote.owned(p,remote.id))
assert(not SGGateRemote.handleRequest(p,{id=id,instance=leaf.md.sgInstance,remoteId=remote.id,
 driveIdentity=drive.md.sgDriveIdentity,open=true,revision=SGGate.snapshot(id).revision}))
pressed(67);assert(#queue==3 and remote:getContainer()==glovebox)
assert(queue[1].onCompleteFunc and queue[3].onCompleteFunc) -- disable native action merging
assert(not SGGateRemote.activate(p) and #queue==3) -- no repeated F9 borrowing
local pickup=table.remove(queue,1);assert(pickup:complete())
assert(remote:getContainer()==p.inv and not leaf:IsOpen())
local use=table.remove(queue,1);assert(use:isValid());use:start()
clientMode=true;assert(not use:complete() and not leaf:IsOpen());clientMode=false
assert(use:complete() and leaf:IsOpen());use:perform()
assert(remote:getContainer()==p.inv) -- return follows authority completion
finish();assert(remote:getContainer()==glovebox and #p.inv.items==0)
settle()
-- Floor uses exactly the same workflow, and failed power still returns it.
glovebox:Remove(remote);floor:AddItem(remote);drive:getSquare().electricity=false
assert(SGGateRemote.activate(p,remote));finish();assert(remote:getContainer()==floor)
if serverMode then assert(sent[#sent].reason=='power') else assert(p.message=='Tooltip_SG_Drive_power') end
drive:getSquare().electricity=true
-- Missing, locked, broken and out-of-range sources do not grant borrowing.
floor.parent.locked=true;assert(not SGGateRemote.nearest(p));assert(not SGGateRemote.activate(p,remote))
floor.parent.locked=false;remote.broken=true;assert(not SGGateRemote.nearest(p));remote.broken=false
p.x=p.x+21;assert(not SGGateRemote.nearest(p));p.x=p.x-21
floor:Remove(remote);hidden:AddItem(remote);assert(not SGGateRemote.nearest(p));assert(not SGGateRemote.activate(p,remote))
hidden:Remove(remote);floor:AddItem(remote)
-- Loss of access after menu selection prevents the pickup.
assert(SGGateRemote.activate(p));floor.parent.locked=true;assert(not queue[1]:isValid())
queue={};update(p);assert(remote:getContainer()==floor);floor.parent.locked=false
-- Cancellation after pickup returns it once when the source remains available.
assert(SGGateRemote.activate(p));pickup=table.remove(queue,1);assert(pickup:complete())
queue={};update(p);assert(#queue==1);finish();assert(remote:getContainer()==floor)
-- If the origin disappears, leave the item safely in inventory; never teleport.
assert(SGGateRemote.activate(p));pickup=table.remove(queue,1);assert(pickup:complete())
floor.parent.locked=true;queue={};update(p);assert(#queue==0 and remote:getContainer()==p.inv)
floor.parent.locked=false
-- Rebuilding a gate during pickup cannot operate the new assembly.
p.inv:Remove(remote);floor:AddItem(remote)
assert(SGGateRemote.activate(p));pickup=table.remove(queue,1);assert(pickup:complete())
local oldInstance=leaf.md.sgInstance;leaf.md.sgInstance=oldInstance+1
local wasOpen=leaf:IsOpen();finish();assert(leaf:IsOpen()==wasOpen and remote:getContainer()==floor)
leaf.md.sgInstance=oldInstance
floor:Remove(remote);p.inv:AddItem(remote)
-- Carried nested bags/key rings continue to work without any transfers.
local bag=add(p.inv,'Base.KeyRing');bag.bag=true;bag.inv=container()
p.inv:Remove(remote);bag.inv:AddItem(remote)
assert(SGGateRemote.activate(p) and #queue==0 and remote:getContainer()==bag.inv)
settle()
-- The external item's inventory context menu uses the same borrowing wrapper.
Events.OnFillInventoryObjectContextMenu={Add=function(fn) inventoryMenu=fn end}
require 'SG_GateRemoteMenu'
bag.inv:Remove(remote);glovebox:AddItem(remote)
local options={}
local context={addOption=function(_,label,target,callback,...)
 options[#options+1]={target=target,callback=callback,args={...}}
end}
inventoryMenu(0,context,{{items={remote}}})
assert(#options==1)
local option=options[1];assert(option.callback(option.target,unpack(option.args)))
assert(#queue==3 and remote:getContainer()==glovebox)
finish();assert(remote:getContainer()==glovebox)
''')
    print(f'PASS remote access authority={server}: borrow/use/return, inventory bags, cancellation, lost access and ownership')
