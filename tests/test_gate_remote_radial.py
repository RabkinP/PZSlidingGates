"""Remote wheel integration against the installed vanilla vehicle menu (Lua 5.1)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / 'tests/test_gate_drive.py').read_text())
prefix = source.body[:next(i for i, node in enumerate(source.body) if isinstance(node, ast.For))]
ns = {'__file__': str(ROOT / 'tests/test_gate_drive.py')}
exec(compile(ast.Module(body=prefix, type_ignores=[]), '<drive-fixture>', 'exec'), ns)
lua = ns['runtime']()
lua.execute("package.preload['TimedActions/ISInventoryTransferUtil']=function() return true end")
native = Path('E:/SteamLibrary/steamapps/common/ProjectZomboid/media/lua/client/Vehicles/ISUI/ISVehicleMenu.lua')
native_source = native.read_text()
start = 'function ISVehicleMenu.showRadialMenu(playerObj)'
lua.execute('ISVehicleMenu={}\n' + start + native_source.split(start, 1)[1].split(
    'function ISVehicleMenu.doTowingMenu', 1)[0])
lua.execute((native.parents[2] / 'ISUI/ISUIHandler.lua').read_text())
lua.execute(r'''
package.loaded['Vehicles/ISUI/ISVehicleMenu']=true
package.loaded['ISUI/ISUIHandler']=true
-- Inventory transactions have a separate authority/transfer regression suite.
package.preload['SG_GateRemoteAccess']=function() return true end
require 'SG_GateRemote'
function getText(key) return key end
function getTexture(key) return key end
paused=false
function isGamePaused() return paused end
UIManager={getSpeedControls=function() return {getCurrentGameSpeed=function() return paused and 0 or 1 end} end}
JoypadState={players={}};Joypad={Texture={AButton='A'},DPadUp=1}
function setJoypadFocus(num,menu) focus=menu end
function getPlayerScreenLeft() return 0 end
function getPlayerScreenTop() return 0 end
function getPlayerScreenWidth() return 1000 end
function getPlayerScreenHeight() return 800 end
function getSoundManager() return {playUISound=function() end} end
VehicleUtils={getChildWindow=function() end};ISVehiclePartMenu={}
CharacterStat={FATIGUE=1}
menus={}
function getPlayerRadialMenu(num)
 if not menus[num] then
  local m={slices={},sounds={},visible=false}
  function m:clear() self.slices={} end
  function m:addSlice(text,texture,callback,...) table.insert(self.slices,{text=text,callback=callback,args={...}}) end
  function m:isEmpty() return #self.slices==0 end
  function m:isReallyVisible() return self.visible end
  function m:addToUIManager()
   if deferUI then self.pendingVisible=true else self.visible=true end
  end
  function m:undisplay() self.visible=false end
  function m:setX(x) self.x=x end
  function m:setY(y) self.y=y end
  function m:getWidth() return 200 end
  function m:getHeight() return 200 end
  function m:setHideWhenButtonReleased(button) self.hideButton=button end
  menus[num]=m
 end
 return menus[num]
end
-- Real vanilla interior and exterior builders; only vehicle parts are mocked.
local car={}
function car:getSeat() return 2 end
function car:isDriver() return false end
function car:getPartById() end
function car:hasLightbar() return false end
function car:getPassengerDoor() end
function car:isAnyDoorLocked() return false end
function car:isStopped() return true end
function car:getAnimalTrailerSize() return 0 end
function car:getScript() end
function car:getUseablePart() end
function car:getClosestWindow() end
function car:isTrunkLocked() return false end
ISVehicleMenu.FillPartMenu=function() end
ISVehicleMenu.doTowingMenu=function() end
ISWashVehicle={hasBlood=function() return false end}
require 'SG_GateRemoteRadial'
id=SGGate.build(square(30,20,0),'chainlink')
drive=SGGate.installDrive(id,{});drive:getSquare().electricity=true
p=character(drive:getSquare());p.num=1
function p:getPlayerNum() return self.num end
function p:getVehicle() return self.car end
function p:getUseableVehicle() return self.nearCar end
function p:getNearVehicle() end
function getSpecificPlayer() return p end
KeybindId={VEHICLE_RADIAL_MENU=1,ANIMAL_RADIAL_MENU=2,TOGGLE_UI=3}
local core={toggle=true}
function core:isKey(binding,key) return binding==key end
function core:isDoingTextEntry() return false end
function core:getOptionRadialMenuKeyToggle() return self.toggle end
function core:getGameMode() return 'Sandbox' end
function getCore() return core end
AnimalContextMenu={getAnimalToInteractWith=function() end,showRadialMenu=function() end}
function p:setJoypadIgnoreAimUntilCentered(value) self.ignoreAim=value end
function p:getStats() return {getNumVisibleZombies=function() return 0 end,
 getNumChasingZombies=function() return 0 end,getNumVeryCloseZombies=function() return 0 end,
 get=function() return 0 end} end
remote=add(p.inv,SGGateRemote.itemType)
local function remoteSlice(menu)
 local found
 for _,slice in ipairs(menu.slices) do
  if slice.text=='ContextMenu_SG_UseRemote' then assert(not found);found=slice end
 end
 return found
end
local function open()
 local m=getPlayerRadialMenu(p.num);m:undisplay();m:clear()
 ISVehicleMenu.showRadialMenu(p)
 return m
end
-- No nearby car: hidden unless the carried remote matches a gate in range.
assert(not open():isReallyVisible())
assert(SGGateRemote.pair(p,id,SGGate.findRole(id,'leaf').md.sgInstance,remote.id,drive.md.sgDriveIdentity))
local m=open();assert(m.visible and #m.slices==1 and remoteSlice(m))
assert(m.x==400 and m.y==300)
assert(not getPlayerRadialMenu(0).visible) -- split-screen uses the requesting player
ISVehicleMenu.showRadialMenu(p);assert(not m.visible) -- V toggles closed
remote.broken=true;assert(not open().visible);remote.broken=false
p.z=1;assert(not open().visible);p.z=0
local oldX=p.x;p.x=oldX+21;assert(not open().visible);p.x=oldX
p.inv:Remove(remote);assert(not open().visible);p.inv:AddItem(remote)
-- Car options survive both outside and inside; the remote appears only once.
p.nearCar=car;m=open();assert(m.visible and #m.slices>1 and remoteSlice(m))
p.car=car;m=open();assert(m.visible and #m.slices>1 and remoteSlice(m))
ISVehicleMenu.showRadialMenu(p);assert(not m.visible)
-- Adding UI may be deferred until the next UIManager update. Building the
-- interior slice must not depend on visibility immediately after AddUI.
deferUI=true;m=open();assert(m.pendingVisible)
m.visible=true;m.pendingVisible=nil
assert(remoteSlice(m), 'vehicle remote missing when UI visibility is deferred')
deferUI=false;m:undisplay()
paused=true;assert(not open().visible);paused=false
p.car=nil;p.nearCar=nil
JoypadState.players[2]={};m=open()
assert(focus==m and m.hideButton==Joypad.DPadUp and p.ignoreAim)
-- Exercise the real keyboard dispatcher: vanilla refuses V without a car.
-- Our listener runs beside the unchanged vanilla key-start handler.
function keyStart(key) SGGateRemoteRadial.onKeyStartPressed(key);ISUIHandler.onKeyStartPressed(key) end
m:undisplay();keyStart(1);assert(m.visible and remoteSlice(m))
ISUIHandler.onKeyPressed(1);assert(m.visible) -- toggle setting
keyStart(1);assert(not m.visible)
core.toggle=false;keyStart(1);assert(m.visible)
p.x=oldX+21;ISUIHandler.onKeyPressed(1);assert(not m.visible) -- range lost before release
keyStart(1);assert(not m.visible);p.x=oldX
m=open()
-- Selection goes through the existing power/authority path, with fresh checks.
local slice=remoteSlice(m)
drive:getSquare().electricity=false
assert(not slice.callback(unpack(slice.args)) and p.message=='Tooltip_SG_Drive_power')
drive:getSquare().electricity=true
assert(slice.callback(unpack(slice.args)))
assert(SGGate.findRole(id,'leaf'):IsOpen())
-- Another mod wrapping the wheel (Arcadia RV Interiors) keeps its slice even
-- when our remote lookup fails; the error is contained, vanilla still opens.
local sgOutside=ISVehicleMenu.showRadialMenuOutside
function ISVehicleMenu.showRadialMenuOutside(c) sgOutside(c);getPlayerRadialMenu(c:getPlayerNum()):addSlice('UI_enterrvinterior') end
local nearest=SGGateRemote.nearest
SGGateRemote.nearest=function() error('boom') end
local oldPrint=print;print=function() end
p.nearCar=car;m=open();assert(m.visible)
local rv=false;for _,s in ipairs(m.slices) do rv=rv or s.text=='UI_enterrvinterior' end;assert(rv and not remoteSlice(m))
m:undisplay();p.car=car;m=open();assert(m.visible and not remoteSlice(m))
p.car=nil;p.nearCar=nil;m:undisplay();keyStart(1);assert(not m.visible)
print=oldPrint;SGGateRemote.nearest=nearest
''')
print('PASS native V wheels: range, pairing, possession, vehicle options, toggle, pause, split-screen, joypad, activation and foreign wrapper isolation')
